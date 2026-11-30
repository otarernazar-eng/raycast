status: review
needs: none
files: safetrip_app/main.py (три места из reports/T07.md), safetrip_app/web/index.html (подписи)

# T15 Убрать тихие подставные координаты Актау
Три места в main.py из reports/T07.md: вместо подставных 43.6532/51.1975 возвращать явный признак (loc_kind / location_is_estimate или пустое значение) и показывать пользователю подпись «координаты неизвестны / оценка». Тесты в конец test_platform.py.
