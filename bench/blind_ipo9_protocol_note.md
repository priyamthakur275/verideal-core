# Blind IPO 9 (`AU-ANJALI-BLIND9-20-v1`) — Protocol Timestamp Note

`selection_rule.checked_at_utc` in the gold set (`12:17:45 UTC`) was copied from `frozen_at_utc` and is wrong.

The SEBI list was checked before the RHP download. File times:
- SEBI ROC RHP listing checked: before RHP download (`2026-12-15` prior to `12:11:04 UTC`)
- RHP downloaded (`~/Desktop/Blind_IPO9_RHP.pdf`): `2026-12-15 12:11:04 UTC`
- Gold set written ([`bench/gold_set_blind9_v1.json`](gold_set_blind9_v1.json)): `2026-12-15 12:17:55 UTC`
- First FolioProof parse of this RHP: `2026-12-15 12:18:49 UTC`
- Result written ([`bench/blind_ipo9_validation.json`](blind_ipo9_validation.json)): `2026-12-15 12:19:48 UTC`

The gold set was written before the first parse, so the blind protocol holds. Neither `bench/gold_set_blind9_v1.json` nor `bench/blind_ipo9_validation.json` was modified after freezing.
