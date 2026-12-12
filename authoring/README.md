# Исходники схем и PDF

`build_diagrams.py` создаёт редактируемый draw.io, SVG, векторные PDF и таблицу маршрутов из кода сборки.

`build_pdfs.py` создаёт презентацию и полный отчёт из проверенных кадров, документации и схем. Общие показатели берутся из release_info.json. Видимые тексты слайдов редактируются в этом файле. Текст доклада находится в speech.md; номера слайдов, тайминг и источники сохраняются в presentation-notes.json.

Для пересборки нужен Windows с Arial, Python 3.21/3.22 и пакеты `reportlab`, `pypdf`. Они нужны только для оформления, не для запуска самой теплицы.

```powershell
python -m pip install reportlab pypdf
python authoring/build_diagrams.py
python authoring/build_pdfs.py
```

Сначала обновите фактические журналы командой `python tools/verify_submission.py` из папки project и при необходимости кадры командой `python tools/capture_demo.py`. При изменении результатов согласуйте release_info.json с фактическими журналами и исходными Markdown. Затем перегенерируйте схемы и PDF. Текущая версия согласована по 77 тестам, 41 маршрутам, 42 кадрам и 11 слайдам; результаты проверяются до публикации комплекта.
