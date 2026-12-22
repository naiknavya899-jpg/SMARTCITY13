import ipaddress
import os
import re
import stat
from pathlib import Path

from dotenv import dotenv_values, set_key

DLT_VARIABLE = re.compile(r"\{#var#\}", re.IGNORECASE)
FLOW_VARIABLE = re.compile(r"##(VAR[1-4])##", re.IGNORECASE)
FLOW_ENDPOINT = "https://control.msg91.com/api/v5/flow"


def validate_template_mapping(dlt_content: str, flow_content: str) -> dict:
    """Compare a user-supplied approved DLT body to its MSG91 Flow rendering.

    DLT's {#var#} markers and MSG91 Flow's ##VARn## fields are distinct
    syntaxes. This checks the submitted copies; it cannot query carrier approval.
    """
    dlt_content = (dlt_content or "").strip()
    flow_content = (flow_content or "").strip()
    dlt_count = len(DLT_VARIABLE.findall(dlt_content))
    flow_tokens = [match.upper() for match in FLOW_VARIABLE.findall(flow_content)]
    errors = []
    if dlt_count not in (1, 2):
        errors.append("MSG91's current India DLT guidance supports 1–2 variables per content template; register a matching template if needed.")
    expected = [f"VAR{index}" for index in range(1, dlt_count + 1)]
    if flow_tokens != expected:
        errors.append("MSG91 Flow must use each matching placeholder once and in order: " + ", ".join(f"##{item}##" for item in expected) + ".")
    mapped_dlt = DLT_VARIABLE.sub(lambda match, i=iter(range(1, dlt_count + 1)): f"##VAR{next(i)}##", dlt_content)
    normalize = lambda value: re.sub(r"\s+", " ", value.strip())
    if dlt_count and normalize(mapped_dlt) != normalize(flow_content):
        errors.append("The Flow message's fixed text does not match the supplied DLT content template after translating variable markers.")
    return {
        "valid": not errors,
        "dlt_variable_count": dlt_count,
        "flow_variables": flow_tokens,
        "expected_variables": expected,
        "errors": errors,
        "warning": "The entered text can be compared locally, but DLT approval, variable tags, and active MSG91 Flow mapping must be confirmed in your provider portals.",
    }


def write_backend_env(updates: dict[str, str], *, replace_existing: bool, env_path: Path, environ=None) -> dict:
    """Persist only approved SMS setup fields, preserving unrelated .env lines."""
    environ = os.environ if environ is None else environ
    env_path = Path(env_path)
    existing_file = dotenv_values(env_path) if env_path.exists() else {}
    for name in updates:
        file_value = existing_file.get(name)
        process_value = environ.get(name)
        if process_value and process_value != file_value:
            raise ValueError(f"{name} is supplied by the host process environment; update it in that environment instead.")
        if (file_value or process_value) and not replace_existing:
            raise FileExistsError(f"{name} is already configured. Confirm replacement explicitly to change it.")
    env_path.parent.mkdir(parents=True, exist_ok=True)
    for name, value in updates.items():
        set_key(str(env_path), name, value, quote_mode="always")
    if os.name != "nt":
        env_path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    return {"configured_names": list(updates), "file_permissions_restricted": os.name == "nt" or (env_path.stat().st_mode & 0o077) == 0}


def variables_for_flow(variables: dict[str, str], flow_content: str) -> dict[str, str]:
    keys = {match.upper() for match in FLOW_VARIABLE.findall(flow_content or "")}
    return {key: variables[key] for key in sorted(keys) if key in variables}


def is_loopback_address(value: str | None) -> bool:
    if not value:
        return False
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return value.lower() == "localhost"
