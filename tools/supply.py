"""Installed dependency inventory, runtime closure, wheel notices and CycloneDX SBOM."""

import json
import re
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

from packaging.requirements import Requirement

ROOT = Path(__file__).resolve().parents[1]
REVIEWED_WHEEL_LICENSES = {
    ("colorama", "0.4.6"): "BSD-3-Clause",
    ("jinja2", "3.1.6"): "BSD-3-Clause",
    ("markdown-it-py", "4.3.0"): "MIT",
    ("mdurl", "0.1.2"): "MIT",
    ("pathspec", "1.1.1"): "MPL-2.0",
    ("pip-audit", "2.10.1"): "Apache-2.0",
    ("tomli-w", "1.2.0"): "MIT",
}


def norm(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def main():
    lock_text = (ROOT / "backend/requirements-dev.lock").read_text(encoding="utf-8")
    releases = {name: {} for name in re.findall(r"(?m)^([A-Za-z0-9_.-]+)==", lock_text)}
    extras = {}
    queue = []
    for line in (ROOT / "backend/requirements.in").read_text().splitlines():
        if line and not line.startswith("#"):
            requirement = Requirement(line)
            name = norm(requirement.name)
            extras.setdefault(name, set()).update(requirement.extras)
            queue.append(name)
    seen = {}
    while queue:
        name = queue.pop(0)
        requested = extras.get(name, set())
        if name in seen and requested <= seen[name]:
            continue
        seen[name] = set(requested)
        distribution = metadata.distribution(name)
        for value in distribution.requires or []:
            requirement = Requirement(value)
            if requirement.marker and not any(
                requirement.marker.evaluate({"extra": extra}) for extra in ["", *requested]
            ):
                continue
            dependency = norm(requirement.name)
            before = set(extras.get(dependency, set()))
            extras.setdefault(dependency, set()).update(requirement.extras)
            if dependency not in seen or extras[dependency] != before:
                queue.append(dependency)
    text = (ROOT / "backend/requirements-dev.lock").read_text()
    sections = re.split(r"(?m)^(?=[A-Za-z0-9][A-Za-z0-9_.-]*==)", text)
    runtime = sections[0] + "".join(
        section for section in sections[1:] if norm(section.split("==", 1)[0]) in seen
    )
    (ROOT / "backend/requirements.lock").write_text(runtime, encoding="utf-8")
    items = []
    notices = []
    for name, info in sorted(releases.items()):
        distribution = metadata.distribution(name)
        license_value = (
            distribution.metadata.get("License-Expression")
            or distribution.metadata.get("License")
            or "UNKNOWN — review included license files"
        )
        license_value = REVIEWED_WHEEL_LICENSES.get((name, distribution.version), license_value)
        if len(license_value) > 120:
            license_value = "See distributed license text"
        files = [
            file
            for file in distribution.files or []
            if (
                ".dist-info/licenses/" in str(file).replace("\\", "/")
                or str(file)
                .lower()
                .endswith(("/license", "/license.txt", "/license.md", "/copying", "/notice"))
            )
            and Path(distribution.locate_file(file)).is_file()
        ]
        for file in files:
            notices.append(
                "\n\n===== "
                + name
                + " "
                + distribution.version
                + " / "
                + str(file)
                + " =====\n"
                + Path(distribution.locate_file(file)).read_text(encoding="utf-8", errors="replace")
            )
        items.append(
            {
                "name": name,
                "version": distribution.version,
                "license": license_value,
                "scope": "runtime" if name in seen else "development",
                "license_files": [str(f) for f in files],
                "source": f"https://pypi.org/project/{name}/{distribution.version}/",
            }
        )
    directory = ROOT / "docs/evidence"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "dependencies.json").write_text(json.dumps(items, indent=2), encoding="utf-8")
    notices_path = ROOT / ".local/notices"
    notices_path.mkdir(parents=True, exist_ok=True)
    (notices_path / "python-notices.txt").write_text("".join(notices), encoding="utf-8")
    components = [
        {
            "type": "library",
            "name": i["name"],
            "version": i["version"],
            "scope": "required" if i["scope"] == "runtime" else "optional",
            "purl": f"pkg:pypi/{i['name']}@{i['version']}",
        }
        for i in items
    ]
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.6",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(UTC).isoformat(),
            "component": {"type": "application", "name": "ContractLab", "version": "0.1.0"},
        },
        "components": components,
    }
    (directory / "python-sbom.json").write_text(json.dumps(sbom, indent=2), encoding="utf-8")
    lines = [
        "# Сторонние компоненты",
        "",
        f"Фактическое Python окружение: {len(items)} distributions; runtime closure: {len(seen)}. Источники: installed wheel METADATA/license files, exact/hash locks. Полный реестр docs/evidence/dependencies.json; SBOM python-sbom.json. Это инвентаризация, не утверждение коммерческой готовности всего поставляемого дерева.",
        "",
        "| Компонент | Версия | Область | Лицензия из wheel |",
        "| --- | --- | --- | --- |",
    ]
    lines += [
        f"| {i['name']} | {i['version']} | {i['scope']} | {i['license'].replace('|', '/').replace(chr(10), ' ')} |"
        for i in items
    ]
    lines += [
        "",
        "Python wheel notices сохраняются в .local/notices/python-notices.txt и должны входить в release. Psycopg LGPL-3.0 допускает коммерческое использование с обязательствами: сохранять уведомления/лицензию, доступ к соответствующему source, возможность замены динамической библиотеки; psycopg-binary содержит libpq/OpenSSL с отдельными notices. cryptography имеет Apache-2.0 OR BSD-3-Clause; bundled OpenSSL также проверяется. Unknown/custom записи требуют отдельного review перед распространением.",
        "",
        "PostgreSQL 17.12-3 Windows ZIP получен с официального EDB по ссылке postgresql.org; SHA-256 подтверждён. PGADMIN/StackBuilder и другие ненужные бинарники не запускаются и не поставляются как runtime приложения. PostgreSQL License и вложенные сторонние notices должны сохраняться при распространении native bundle.",
        "",
        "Python 3.14/Node 24/Git и браузер используются как заранее доступные инструменты, не копируются в исходный release. Playwright использует существующий Chromium headless shell 156.0.8078.4; браузер не включается в исходники. npm tree фиксируется frontend/package-lock.json; его notices/SBOM формируются отдельно. Окончательное лицензирование собственного кода (A-10), native distribution review и production release gate остаются открытыми.",
        "",
        "npm inventory/SBOM: docs/evidence/npm-licenses.json и npm-sbom.json, фактически установленное дерево (optional binaries других OS не поставляются). .local/notices/npm-notices.txt включается в source release как LICENSES/npm-notices.txt. React MIT, Swagger UI Apache-2.0, Mermaid MIT. MPL-2.0 pathspec — file-level copyleft для модификаций этого компонента, изменений upstream нет. Полные wheel license files сохранены для записей без SPDX metadata. Нет обязательного paid runtime; права на собственный код и юридическая готовность продукта не подразумеваются лицензиями зависимостей.",
    ]
    (ROOT / "THIRD_PARTY.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "python_distributions": len(items),
                "runtime": len(seen),
                "unknown_license_metadata": sum(i["license"].startswith("UNKNOWN") for i in items),
            }
        )
    )


if __name__ == "__main__":
    main()
