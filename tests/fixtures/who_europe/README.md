# Recorded WHO/Europe API answers

These JSON files are answers from the WHO/Europe Data Warehouse API (https://dw.euro.who.int/api/v5), recorded with `scripts/record_fixtures.py`: files 00 to 10 on 2026-12-08, and the Russian answers (files 11 to 18, asked for with `lang=RU`, recorded with `--russian`) on 2026-12-21. The catalogue answers (`/measures` and `/data_sets/HFAMDB`) are trimmed to a subset of measures so the files stay small. `index.json` maps each request to its file, and the offline tests replay them.

Source: WHO Regional Office for Europe, European Health Information Gateway, https://gateway.euro.who.int. The data are WHO material, published under CC BY-NC-SA 3.0 IGO unless stated otherwise (https://www.who.int/about/policies/publishing/copyright). That licence applies to these files, while the code in this repository is under the MIT licence.
