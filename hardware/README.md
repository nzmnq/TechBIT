# TechBIT Hardware

| Тека | Що це | Стан |
|---|---|---|
| [`v2/`](v2/README.md) | Плати для фур: `main_module_v2` (4 колеса) і `cab_screen_v2` (кабіна), генератори, документація, BOM | `rev A`, не зібрано й не перевірено |
| [`archive/v1/`](archive/v1/README.md) | Плати першого MVP: колісний вузол `Wheel_Sensor_Amplifier` і головний блок `S3_Master_Hub`, корпуси, PDF для друку | Архів: зібрано, їздило на Hyundai Santa Fe, далі не розвиваємо |

- Плати v2 створюють скрипти з `v2/scripts/`. Файли `.kicad_sch` руками не правимо: зміни вносимо в генератор.
- Скрипти шукають плати за відносним шляхом, тому `kicad/` і `scripts/` мають лежати поруч.
- Старі плати v2 (`axle_node_v2`, `comm_node_v2`) — у `v2/kicad/archive/`.
