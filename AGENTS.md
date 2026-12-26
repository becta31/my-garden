# My Garden — инструкции разработчикам и агентам

Для функциональных изменений применяйте GitHub Spec Kit 1.5.1 и конституцию
[My Garden](.specify/memory/constitution.md). Навыки Codex находятся в
`.agents/skills/`. До реализации функционального изменения согласуйте
спецификацию, затем план и задачи; проверяйте согласованность и полноту.

Используйте `$speckit-specify`, `$speckit-clarify`, `$speckit-plan`,
`$speckit-checklist`, `$speckit-tasks`, `$speckit-analyze`,
`$speckit-implement`, `$speckit-converge`. Для изменения конституции —
`$speckit-constitution`. Сохраняйте спецификации в `specs/`.

- Работайте в отдельной ветке от актуальной `main`; не сливайте PR и не
  запускайте деплой или реальные Telegram smoke-тесты без согласия владельца.
- Не меняйте данные ухода и конфигурацию эксплуатации вне объёма задачи.
- Перед PR выполните `python -m unittest discover -s tests -v` и
  `node --test tests/worker.test.mjs` без реальных секретов и отправок.
- Проверяйте актуальность `main`, особенно при изменениях JSON: бот пишет
  историю в рабочую ветку автоматически.

CLI при необходимости: `uv tool install specify-cli==1.5.1`.
Код бота не зависит от Spec Kit; не добавляйте его в `requirements.txt`.
