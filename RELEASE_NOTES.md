# QuietFeed v0.3.0

## English

- See why a story was accepted, hidden, quarantined or selected. Inspect the source domain, matching rule and final position. The recent view is limited to 24 decisions over 48 hours.
- Optionally place a calm, positive or constructive quotation after difficult news. The order can change within an already selected edition. The daily cap and verified alert channel stay separate.
- Import, check, preview, save and export local `.qf` programs. Reader and developer libraries are separate. Applying an imported program requires confirmation.
- Try the **experimental Russian filter without neural networks**. It is off by default. Editable text thresholds and individual explanations help review a broad shortlist. Rules can make mistakes. The reader never verifies claims automatically or uses the CLI's manual evidence ledger.
- Inspect a fictional edition on a disposable port with `python launch.py --preview --lab`. Omit `--lab` for the default example.

The application version is 0.3.0. The wire protocol remains 1.0. Existing programs and profiles can be used without enabling the new options. Back up your local data and configuration before upgrading. Install the complete source tree with the updated requirements and restart your own node. Keep personal exports, sources, evidence files and credentials private.

## Русский

- Узнайте, почему новость прошла отбор, была скрыта, попала в карантин или вошла в выпуск. В журнале видны домен, сработавшее правило и позиция в выпуске. Журнал показывает до 24 решений за 48 часов.
- По желанию меняйте порядок уже выбранных карточек после тяжёлых тем. Баланс выключен по умолчанию. Дневной лимит и отдельные проверенные оповещения сохраняются.
- Открывайте и проверяйте программы `.qf`, сравнивайте изменения и сохраняйте свои шаблоны. Для применения нужна отдельная команда. У читателя и разработчика свои библиотеки.
- Пробуйте **экспериментальный фильтр без нейросетей**. Он выключен по умолчанию. Пороги можно менять. Словари могут ошибаться. Достоверность материалов автоматически не устанавливается. Ручная сверка доступна только в отдельной утилите.
- На Windows откройте PowerShell в каталоге проекта и выполните `& ".\Открыть ленту.cmd" --preview --lab`. Пример запустится на отдельном порту с вымышленными данными. Уберите `--lab` для обычного примера.

Протокол 1.0 и поддержка прежних программ сохранены. Перед обновлением сделайте резервную копию своих данных и настроек. Установите весь проект с обновлёнными зависимостями. Не публикуйте рабочую базу, личные профили, файлы сверки или ключи.

[English guide](https://github.com/Shevajungle/QuietFeed/blob/v0.3.0/README.md) · [Русское руководство](https://github.com/Shevajungle/QuietFeed/blob/v0.3.0/README.ru.md) · [Study and limitations / Отчёт и ограничения](https://github.com/Shevajungle/QuietFeed/blob/v0.3.0/plugins/lab/REPORT.md)
