"""Autonomous HTML exports escape every untrusted field and load no external resources."""

from jinja2 import Environment, select_autoescape

TEMPLATE = """<!doctype html>
<html lang="ru">

<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>
ContractLab — отчёт</title>

<style>
body{font:16px system-ui;
color:#172334;
max-width:1100px;
margin:40px auto;
padding:20px}table{border-collapse:collapse;
width:100%}td,th{border:1px solid #c7d0de;
padding:12px;
text-align:left;
overflow-wrap:anywhere}code{white-space:pre-wrap}header{border-bottom:3px solid
#1958d2}small{color:#42536b}</style>

<header>
<h1>
ContractLab</h1>
<p>
Режим: {{ report.mode }} · Итог: <strong>
{{ report.gate }}</strong>
</p>
</header>

<h2>
Полнота проверки</h2>
<p>
Выбрано {{ report.coverage.selected }}, выполнено {{ report.coverage.executed }}, пропущено {{
report.coverage.skipped }}, ошибок {{ report.coverage.errors }}.</p>
<p>
Проверяются только заданные сценарии. Успешный результат не доказывает отсутствие всех регрессий и
уязвимостей.</p>

<h2>
Наблюдения</h2>
<table>
<thead>
<tr>
<th>
Категория / правило</th>

<th>
Операция / указатель</th>

<th>
Объяснение</th>

</tr>
</thead>
<tbody>
{% for f in report.findings %}<tr>
<td>
{{ f.category }} / {{ f.rule_id }}<br>
{{ f.severity }}</td>

<td>
<code>
{{ f.operation }}<br>
{{ f.pointer }}</code>
</td>

<td>
{{ f.message }}{% if f.accepted_reason %}<p>
Принято: {{ f.accepted_reason }}</p>
{% endif %}<small>
{{ f.side }}</small>
</td>

</tr>
{% else %}<tr>
<td colspan="3">
Находок нет;
 полнота проверки указана выше.</td>

</tr>
{% endfor %}</tbody>
</table>

<h2>
Воспроизведение</h2>
<p>
Используйте сохранённый manifest через ContractLab CLI replay. Значения credentials и закрытых
inputs не экспортируются.</p>
<p>
<small>
Формат отчёта v{{ report.schema_version }}. Автономный статический HTML без скриптов.</small>
</p>
</html>"""


def render_html(report: dict) -> str:
    environment = Environment(autoescape=select_autoescape(default=True))
    return environment.from_string(TEMPLATE).render(report=report)
