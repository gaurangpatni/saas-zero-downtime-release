#!/usr/bin/env python3
"""Static check of the Azure Pipelines YAML (it is not run by this repo's CI).

    python3 scripts/check_pipelines.py [pipelines/azure-devops/azure-pipelines.yml]

Checks, starting from the entry file and following every `template:`:
  - every file parses as YAML;
  - every referenced template exists (paths relative to the referencing file);
  - parameters passed to a template are declared there, and every parameter
    without a default is passed;
  - every task is one of the tasks below with a known major version, uses
    only documented inputs, and sets the inputs its Action requires
    (from the Microsoft Learn task reference pages);
  - stage `dependsOn` names exist;
  - the release uses the swap sequence the README describes.
Needs PyYAML (installed with Checkov from config/ci-tools.txt).
"""

from __future__ import annotations

import sys
from pathlib import Path

import yaml

# Documented inputs (and aliases) per task, from the Azure Pipelines task reference.
TASKS: dict[str, set[str]] = {
    "AzureAppServiceManage@0": {
        "azureSubscription",
        "ConnectedServiceName",
        "Action",
        "WebAppName",
        "SpecifySlotOrASE",
        "SpecifySlot",
        "ResourceGroupName",
        "SourceSlot",
        "SwapWithProduction",
        "TargetSlot",
        "PreserveVnet",
        "Slot",
        "ExtensionsList",
        "OutputVariable",
        "AppInsightsResourceGroupName",
        "ApplicationInsightsResourceName",
        "ApplicationInsightsWebTestName",
    },
    "AzureWebApp@1": {
        "azureSubscription",
        "appType",
        "appName",
        "deployToSlotOrASE",
        "resourceGroupName",
        "slotName",
        "package",
        "customDeployFolder",
        "runtimeStack",
        "startUpCommand",
        "siteContainersConfig",
        "customWebConfig",
        "appSettings",
        "configurationStrings",
        "deploymentMethod",
    },
    "PublishPipelineArtifact@1": {
        "targetPath",
        "path",
        "artifact",
        "artifactName",
        "publishLocation",
        "artifactType",
        "fileSharePath",
        "parallel",
        "parallelCount",
        "properties",
    },
    "AzureCLI@2": {
        "azureSubscription",
        "connectedServiceNameARM",
        "scriptType",
        "scriptLocation",
        "scriptPath",
        "inlineScript",
        "arguments",
        "scriptArguments",
        "powerShellErrorActionPreference",
        "addSpnToEnvironment",
        "useGlobalConfig",
        "workingDirectory",
        "cwd",
        "failOnStandardError",
        "powerShellIgnoreLASTEXITCODE",
        "visibleAzLogin",
    },
    "AzureKeyVault@2": {"azureSubscription", "ConnectedServiceName", "KeyVaultName", "SecretsFilter", "RunAsPreJob"},
    "UsePythonVersion@0": {
        "versionSpec",
        "disableDownloadFromRegistry",
        "allowUnstable",
        "addToPath",
        "architecture",
        "githubToken",
    },
    "PublishTestResults@2": {
        "testResultsFormat",
        "testRunner",
        "testResultsFiles",
        "searchFolder",
        "mergeTestResults",
        "failTaskOnFailedTests",
        "failTaskOnFailureToPublishResults",
        "failTaskOnMissingResultsFile",
        "testRunTitle",
        "buildPlatform",
        "platform",
        "buildConfiguration",
        "configuration",
        "publishRunAttachments",
    },
}
SWAP_ACTIONS = {"Swap Slots", "Start Swap With Preview", "Complete Swap", "Cancel Swap"}
EXPECTED_ACTIONS = SWAP_ACTIONS


def _required(task: str, inputs: dict) -> list[str]:
    """Inputs the task reference marks as required, given the other inputs."""
    has = lambda *names: any(n in inputs for n in names)  # noqa: E731
    missing = []
    needs_connection = task in {"AzureAppServiceManage@0", "AzureWebApp@1", "AzureCLI@2", "AzureKeyVault@2"}
    if needs_connection and not has("azureSubscription", "ConnectedServiceName", "connectedServiceNameARM"):
        missing.append("azureSubscription")
    if task == "AzureAppServiceManage@0":
        action = inputs.get("Action", "Swap Slots")
        if action not in SWAP_ACTIONS | {
            "Start Azure App Service",
            "Stop Azure App Service",
            "Restart Azure App Service",
            "Delete Slot",
            "Install Extensions",
            "Enable Continuous Monitoring",
            "Start all continuous webjobs",
            "Stop all continuous webjobs",
        }:
            missing.append(f"valid Action (got {action!r})")
        missing += [n for n in ["WebAppName"] if not has(n)]
        if action in SWAP_ACTIONS | {"Delete Slot"} and not has("ResourceGroupName"):
            missing.append("ResourceGroupName")
        if action in {"Swap Slots", "Start Swap With Preview", "Complete Swap"} and not has("SourceSlot"):
            missing.append("SourceSlot")
        if str(inputs.get("SwapWithProduction", True)).lower() == "false" and not has("TargetSlot"):
            missing.append("TargetSlot")
        if action == "Cancel Swap" and inputs.get("Slot", "production") == "production":
            missing.append("Slot (the source slot of the pending swap, not production)")
    elif task == "AzureWebApp@1":
        missing += [n for n in ["appType", "appName", "package"] if not has(n)]
        if inputs.get("appType") not in (None, "webApp", "webAppLinux"):
            missing.append(f"valid appType (got {inputs.get('appType')!r})")
        if str(inputs.get("deployToSlotOrASE", False)).lower() == "true":
            missing += [n for n in ["resourceGroupName", "slotName"] if not has(n)]
        if inputs.get("deploymentMethod", "auto") not in ("auto", "zipDeploy", "runFromPackage"):
            missing.append(f"valid deploymentMethod (got {inputs.get('deploymentMethod')!r})")
    elif task == "PublishPipelineArtifact@1":
        if not has("targetPath", "path"):
            missing.append("targetPath")
    elif task == "AzureCLI@2":
        missing += [n for n in ["scriptType"] if not has(n)]
        location = inputs.get("scriptLocation", "scriptPath")
        if location == "inlineScript" and not has("inlineScript"):
            missing.append("inlineScript")
        if location == "scriptPath" and not has("scriptPath"):
            missing.append("scriptPath")
    elif task == "AzureKeyVault@2":
        missing += [n for n in ["KeyVaultName"] if not has(n)]
    return missing


class Checker:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.files: set[Path] = set()
        self.stages: list[str] = []
        self.depends: list[tuple[Path, str, str]] = []
        self.actions: list[str] = []
        self.tasks = 0

    def err(self, where: Path, msg: str) -> None:
        self.errors.append(f"{where}: {msg}")

    def load(self, path: Path) -> object:
        try:
            return yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            self.err(path, f"cannot read or parse: {exc}")
            return None

    def check_file(self, path: Path, passed: dict | None = None) -> None:
        doc = self.load(path)
        self.files.add(path)
        if doc is None:
            return
        if not isinstance(doc, dict):
            self.err(path, "top level must be a mapping")
            return
        if passed is not None:
            declared = {p["name"]: p for p in doc.get("parameters", []) or []}
            for name in passed:
                if name not in declared:
                    self.err(path, f"parameter {name!r} passed but not declared")
            for name, p in declared.items():
                if "default" not in p and name not in passed:
                    self.err(path, f"required parameter {name!r} not passed")
        self.walk(doc, path)

    def walk(self, node: object, path: Path) -> None:
        if isinstance(node, list):
            for item in node:
                self.walk(item, path)
            return
        if not isinstance(node, dict):
            return
        if "template" in node and isinstance(node["template"], str):
            ref = (path.parent / node["template"]).resolve()
            if not ref.is_file():
                self.err(path, f"template not found: {node['template']}")
            else:
                self.check_file(ref, node.get("parameters") or {})
        if "stage" in node:
            self.stages.append(node["stage"])
            dep = node.get("dependsOn")
            for d in dep if isinstance(dep, list) else [dep] if isinstance(dep, str) else []:
                self.depends.append((path, node["stage"], d))
        for key, value in node.items():
            if isinstance(key, str) and key.startswith("${{") and isinstance(value, dict):
                for k, v in value.items():  # conditional keys, e.g. dependsOn under ${{ else }}
                    if k == "dependsOn" and "stage" in node:
                        for d in v if isinstance(v, list) else [v]:
                            self.depends.append((path, node["stage"], d))
        if "task" in node:
            self.check_task(node, path)
        for key, value in node.items():
            if key not in ("template", "parameters") or "template" not in node:
                self.walk(value, path)

    def check_task(self, node: dict, path: Path) -> None:
        self.tasks += 1
        task, inputs = node["task"], node.get("inputs") or {}
        if task not in TASKS:
            self.err(path, f"unknown task or version: {task} (add it to TASKS after checking the docs)")
            return
        unknown = sorted(set(inputs) - TASKS[task])
        if unknown:
            self.err(path, f"{task}: undocumented inputs {unknown}")
        missing = _required(task, inputs)
        if missing:
            self.err(path, f"{task} ({inputs.get('Action', '')}): missing {missing}")
        if task == "AzureAppServiceManage@0":
            self.actions.append(inputs.get("Action", "Swap Slots"))


def main() -> int:
    entry = Path(sys.argv[1] if len(sys.argv) > 1 else "pipelines/azure-devops/azure-pipelines.yml").resolve()
    c = Checker()
    c.check_file(entry)
    for path, stage, dep in c.depends:
        if dep not in c.stages:
            c.err(path, f"stage {stage} depends on unknown stage {dep}")
    if set(c.actions) != EXPECTED_ACTIONS:
        c.errors.append(f"swap actions used {sorted(set(c.actions))}, expected {sorted(EXPECTED_ACTIONS)}")
    print(f"Checked {len(c.files)} files, {len(c.stages)} stages, {c.tasks} tasks.")
    print("Stages: " + " -> ".join(c.stages))
    if c.errors:
        print("\n".join(f"ERROR {e}" for e in c.errors))
        return 1
    print("Azure Pipelines YAML: OK (parsed, templates resolved, task inputs match the task reference)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
