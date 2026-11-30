status: review
needs: none
files: safetrip_app/main.py, safetrip_app/safetrip/*.py (только места из reports/T06.md), safetrip_app/tests/test_platform.py (в конец), esp32_cam_usb/core.py (только читать как образец)

# T12 Исправить критичные находки ревью
Источник: reports/T06.md (если его нет, сначала сделай T06). Исправить ВСЕ критичные:
- K1: запись active_cells.json / active_mission.json не повторяется при занятом файле (Windows). Сделать повтор по образцу esp32_cam_usb/core.py, около 5 строк.
- K2/K3: отметка ячейки и «стоп» от СТАРОЙ миссии не должны менять текущую: проверять mission id / incident uid на сервере, при несовпадении отвечать 409.
- Любая другая критичная из отчёта.
Для каждой правки тест, который падает на старом коде и проходит на новом. Все тесты зелёные. В reports/T12.md перечислить правки.
