"""Contract tests: brief section 5.1 (T-001), Appendix A and boundary cases. Run: python -m unittest discover -s tests"""

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from safetrip.assess import Mitigations, assess_trip  # noqa: E402
from safetrip.cli import read_jsonl  # noqa: E402
from safetrip.geo import Graph  # noqa: E402
from safetrip.kb import KnowledgeBase, skeleton  # noqa: E402
from safetrip.qa import Assistant  # noqa: E402
from safetrip.sos import make_sos  # noqa: E402

DATA = ROOT / "data"
TG = Graph.load(DATA / "geo" / "test_graph.geojson")
RG = Graph.load(DATA / "geo" / "roads.geojson")
KB = KnowledgeBase.load()
MITS = Mitigations.load()
TRIPS = {t["trip_id"]: t for t in read_jsonl(DATA / "trips_val_synth.jsonl")}


def run(tid):
    return assess_trip(TRIPS[tid], TG, KB, MITS)


def codes(res):
    return sorted((f["code"], f["segment"], f["day"]) for f in res["factors"])


class TestT001(unittest.TestCase):
    def test_example(self):
        r = run("T-001")
        self.assertEqual(r["risk"], "red")
        self.assertEqual(r["segments"][0]["distance_km"], 90.0)
        self.assertEqual(r["segments"][0]["drive_min"], 120)
        self.assertEqual(r["segments"][0]["id"], "A-C")
        f = r["factors"][0]
        self.assertEqual((f["code"], f["segment"], f["day"]), ("fuel_gap", "A-C", 1))
        self.assertEqual(f["evidence"], {"distance_km": 90.0, "available_range_km": 100.0})
        self.assertEqual([m["code"] for m in r["mitigations"]], ["fuel_at_start"])
        self.assertEqual(r["arrivals"][0]["at"], "2026-11-28T16:00+05:00")
        for lg in ("ru", "kk", "en"):
            self.assertTrue(r[f"summary_{lg}"])

    def test_80_percent_boundary(self):
        self.assertEqual(run("FUEL-02")["factors"], [])
        self.assertEqual(run("FUEL-02")["risk"], "green")


class TestAppendixA(unittest.TestCase):
    def test_sor_5_vs_6(self):
        self.assertEqual(codes(run("SOR-02")), [])
        self.assertEqual(codes(run("SOR-04")), [("sor_wet", "S", 1)])
        self.assertEqual(run("SOR-04")["risk"], "red")

    def test_sor_two_days_only_second(self):
        self.assertEqual(codes(run("SOR-2DAY")), [("sor_wet", "S", 2)])

    def test_after_sunset_boundaries(self):
        self.assertEqual(codes(run("SUN-0030")), [("after_sunset", "C", 1)])
        self.assertEqual(run("SUN-0030")["risk"], "yellow")
        self.assertEqual(codes(run("SUN-1700")), [])
        self.assertEqual(codes(run("SUN-0800")), [])

    def test_offroad_no_coverage_red(self):
        r = run("OFF-1")
        self.assertEqual({f["code"] for f in r["factors"]}, {"no_coverage_long", "single_vehicle_offroad"})
        self.assertEqual(r["risk"], "red")
        self.assertEqual(run("OFF-2")["risk"], "yellow")

    def test_cliff_30_vs_29(self):
        self.assertEqual(codes(run("CLIFF-03")), [])
        self.assertEqual(codes(run("CLIFF-01")), [("cliff_camp", "camp1", 1)])
        self.assertEqual(run("CLIFF-01")["risk"], "yellow")

    def test_sacred_only_is_green(self):
        r = run("SACRED-1")
        self.assertEqual(r["risk"], "green")
        self.assertEqual(codes(r), [("sacred_site_rules", "K1", 1)])

    def test_other_boundaries(self):
        self.assertEqual(codes(run("WIND-02")), [])           # exactly 15 m/s
        self.assertEqual(codes(run("WIND-03")), [("wind_dust", "W", 1)])
        self.assertEqual(codes(run("LONG-3")), [])           # exactly 480 min
        self.assertEqual(codes(run("LONG-4")), [("long_drive", "day", 1)])
        self.assertEqual(codes(run("HEAT-01")), [])           # 38 degrees is not > 38
        self.assertEqual(codes(run("HEAT-03")), [])           # exactly 5 L / person / day
        self.assertEqual(codes(run("4WD-1")), [("vehicle_mismatch", "J", 1)])
        self.assertEqual(codes(run("PERMIT-1")), [("permit_required", "R", 1)])


class TestInsufficientData(unittest.TestCase):
    def test_missing_field_is_named_never_green(self):
        r = run("MISS-1")
        self.assertEqual(r["status"], "insufficient_data")
        self.assertIsNone(r["risk"])
        self.assertIn("vehicle.drive", r["missing"])


class TestRouting(unittest.TestCase):
    def test_tie_break_lexicographic(self):
        from safetrip.geo import Graph as G
        edges = [
            {"id": "b1", "from": "A", "to": "M", "km": 5, "surface": "asphalt", "minutes": 5},
            {"id": "a1", "from": "A", "to": "N", "km": 5, "surface": "asphalt", "minutes": 5},
            {"id": "b2", "from": "M", "to": "Z", "km": 5, "surface": "asphalt", "minutes": 5},
            {"id": "a2", "from": "N", "to": "Z", "km": 5, "surface": "asphalt", "minutes": 5},
        ]
        for e in edges:
            for f in ("offroad", "requires_4wd", "no_coverage", "sor", "open_terrain", "restricted"):
                e[f] = False
        g = G(edges, {})
        self.assertEqual([e["id"] for e in g.shortest_path("A", "Z")], ["a1", "a2"])

    def test_real_graph_route(self):
        p = RG.shortest_path("aktau", "bozzhyra")
        self.assertEqual(round(sum(e["km"] for e in p), 1), 300.0)


class TestAssistant(unittest.TestCase):
    def setUp(self):
        self.a = Assistant(RG, KB)

    def test_rules_all_languages_with_citation(self):
        for lang, q in (("ru", "Какие правила посещения Бекет-Ата?"), ("kk", "Бекет атаға баруда қандай ережелер бар?"),
                        ("en", "What are the visiting rules for Beket-Ata?")):
            r = self.a.ask({"qid": "x", "lang": lang, "question": q})
            self.assertFalse(r["abstained"])
            self.assertEqual(r["citations"], ["kb:place:beket_ata#rules"])

    def test_translit_variants_of_bozzhyra(self):
        for name in ("Бозжыра", "Бозжира", "Bozzhyra", "Bozjyra", "Боджира", "бозжыраға"):
            self.assertEqual(KB.find_places(f"Расскажи про {name}")[:1], ["bozzhyra"], name)

    def test_refuse_missing_fact(self):
        for lang, q in (("ru", "Какие часы работы у Бозжыры?"), ("kk", "Бозжыра жұмыс уақыты қандай?"),
                        ("en", "What are the opening hours of Bozzhyra?")):
            r = self.a.ask({"qid": "x", "lang": lang, "question": q})
            self.assertTrue(r["abstained"])
            self.assertEqual(r["citations"], [])

    def test_sunset_answer_matches_brief_example(self):
        ctx = {"trip_id": "T-001", "node": "aktau", "target": "shetpe", "now": "2026-11-28T14:00:00+05:00",
               "sunset_at": "2026-11-28T17:00:00+05:00"}
        r = self.a.ask({"qid": "q", "lang": "ru", "question": "Успею ли до заката?", "context": ctx})
        self.assertTrue(r["answer"].startswith("Да"))
        self.assertIn("15:45", r["answer"])
        self.assertEqual(r["citations"], ["calc:T-001#route"])

    def test_nearest_fuel_tie_goes_to_smaller_id(self):
        r = self.a.ask({"qid": "f", "lang": "en", "question": "Where is the nearest gas station?",
                        "context": {"node": "tuzbair", "fuel_available": ["zhanaozen", "shetpe"]}})
        self.assertIn("Shetpe", r["answer"])

    def test_nearest_hospital_starts_from_named_place_not_from_a_hospital(self):
        # "больница" also matches "Больница Бейнеу": the answer must not be "0.0 km from itself".
        r = self.a.ask({"qid": "m", "lang": "ru", "question": "Где ближайшая больница от Тузбаира?"})
        self.assertFalse(r["abstained"])
        self.assertNotIn(" 0.0 км", r["answer"])
        self.assertEqual(r["calc"][next(iter(r["calc"]))]["from"], "tuzbair")

    def test_brief_question_route_to_beket_ata_is_partial_not_a_made_up_route(self):
        # Brief, section 12: "бекет атаға қай жолмен барамыз". "бекет" must not become a start/end at Mount Bokty.
        r = self.a.ask({"qid": "b", "lang": "kk", "question": "Бекет атаға қай жолмен барамыз?"})
        self.assertFalse(r["abstained"])
        self.assertNotIn("Боқты", r["answer"])
        self.assertIn("kb:place:beket_ata#description", r["citations"])

    def test_route_from_to_in_text(self):
        r = self.a.ask({"qid": "f", "lang": "en", "question": "route from Zhanaozen to Beket-Ata"})
        self.assertFalse(r["abstained"])
        self.assertIn("Zhanaozen → Beket-Ata", r["answer"])

    def test_phone_signal_is_about_coverage_not_a_phone_number(self):
        r = self.a.ask({"qid": "s", "lang": "en", "question": "is there phone signal at bozjyra"})
        self.assertFalse(r["abstained"])
        self.assertEqual(r["citations"], ["kb:place:bozzhyra#description"])

    # ---- live tourist questions (team check, 2026-12-01) ----
    def test_we_are_standing_is_not_masat_ata(self):
        r = self.a.ask({"qid": "L03", "lang": "ru", "question": "где ближайшая запрвка если мы стоим у Бозжыры?"})
        self.assertEqual(r["calc"]["calc:L03#nearest_fuel"]["from"], "bozzhyra")

    def test_kazakh_ablative_aktau_is_the_start(self):
        r = self.a.ask({"qid": "L09", "lang": "kk", "question": "Ақтаудан Бекет-Атага калай баруға болады, қанша км жол?"})
        calc = r["calc"]["calc:L09#route"]
        self.assertEqual((calc["from"], calc["to"]), ("aktau", "beket_ata"))

    def test_station_opening_hours_are_not_a_distance(self):
        r = self.a.ask({"qid": "L14", "lang": "kk", "question": "Жаңаөзен Оңтүстік ЖҚС жұмыс уақыты қандай, түнде істей ме?"})
        self.assertEqual(r["citations"], ["kb:place:azs_zhanaozen_south#hours"])

    def test_hours_unknown_abstains_instead_of_nearest_station(self):
        r = self.a.ask({"qid": "L06", "lang": "ru", "question": "во скока открываеться АЗС в Шетпе и какие часы работы у Бозжыры?"})
        self.assertTrue(r["abstained"])

    def test_coverage_in_kazakh_for_two_places(self):
        r = self.a.ask({"qid": "L10", "lang": "kk", "question": "Bozjyra мен Оғланды жақта сеть бар ма, интернет ұстайма?"})
        self.assertFalse(r["abstained"])
        self.assertEqual(r["citations"], ["kb:place:bozzhyra#description", "kb:place:beket_ata#description"])

    def test_after_rain_in_kazakh_uses_place_description(self):
        r = self.a.ask({"qid": "L12", "lang": "kk", "question": "жаңбырдан кейін Тұзбайыр сорына машинамен кіруге болама?"})
        self.assertEqual(r["citations"], ["kb:place:tuzbair#description"])

    def test_one_car_without_4wd_gives_safety_measures(self):
        for qid, lang, q in (("L08", "ru", "можно ли ехать на Боджиру одной машиной на кроссовере без 4WD?"),
                             ("L16", "kk", "Тұзбайырға бір машинамен ғана шығуға бола ма или опасно?"),
                             ("L24", "en", "is it safe to go to Bozjyra solo in one car without another 4x4?")):
            r = self.a.ask({"qid": qid, "lang": lang, "question": q})
            self.assertFalse(r["abstained"], qid)
            self.assertIn("kb:mitigation:second_vehicle", r["citations"], qid)
            self.assertIn(f"calc:{qid}#access", r["citations"], qid)

    def test_nearest_hospital_and_fuel_both_answered(self):
        r = self.a.ask({"qid": "L19", "lang": "en", "question": "where is the nearest hospital and gas station from Tuzbayir salt flat?"})
        self.assertIn("calc:L19#nearest_fuel", r["citations"])
        self.assertIn("calc:L19#nearest_medical", r["citations"])

    def test_ordinary_word_does_not_add_a_second_place(self):
        r = self.a.ask({"qid": "QT", "lang": "kk", "question": "Бекет атаға қалай киіну керек?"})
        self.assertNotIn("Құрық", r["answer"])

    def test_explicit_lang_beats_detection(self):
        r = self.a.ask({"qid": "l", "lang": "en", "question": "Бекет-Ата rules?"})
        self.assertTrue(r["answer"].startswith("Visiting rules"))


class TestSos(unittest.TestCase):
    def test_length_ascii_and_coordinates_prompt(self):
        r = make_sos(43.4150, 54.0700, 2, "Toyota Prado 4WD", 8, "Увязли в солончаке " * 20)
        self.assertLessEqual(r["length"], 160)
        self.assertTrue(r["text"].isascii())
        self.assertEqual(r["status"], "prepared")
        self.assertEqual(make_sos(None, None, 2, "x", 1, "y")["status"], "coordinates_required")


class TestExtendedContract(unittest.TestCase):
    def test_kb_has_at_least_100_places(self):
        self.assertGreaterEqual(len(KB.places), 100)
        for p in KB.places:
            self.assertIn("source", p)
            self.assertIn("source_date", p)
            self.assertEqual(len(p["coordinates"]), 2)

    def test_partial_answer_confirms_and_names_missing(self):
        a = Assistant(RG, KB)
        r = a.ask({"qid": "p1", "lang": "ru", "question": "Расскажи про Боджиру и сколько стоит билет?"})
        self.assertFalse(r["abstained"])
        self.assertIn("kb:place:bozzhyra#description", r["citations"])
        self.assertIn("билет", r["answer"].lower())

    def test_hybrid_beats_baseline_with_zero_hallucinations(self):
        from tools.evaluate import eval_qa
        res = eval_qa()
        self.assertEqual(res["hybrid"]["failures_count"], 0)
        self.assertGreater(res["gain_over_baseline_points"], 0)
        for lg in ("ru", "kk", "en"):
            self.assertEqual(res["hybrid"]["per_lang"][lg]["invented"], 0)

    def test_safe_alternative_avoids_wet_sor(self):
        trip = {
            "trip_id": "ALT-1",
            "days": [{"day": 1, "nodes": ["aktau", "bozzhyra"], "start_at": "2026-12-01T08:00:00+05:00", "stops": []}],
            "vehicle": {"drive": "4WD", "full_range_km": 600, "fuel_fraction": 1.0},
            "vehicles": 2, "people": 2, "water_l": 30,
            "weather": {"temp_c": 20, "gust_m_s": 5, "rain_72h_mm": 10},
            "fuel_available": ["aktau", "zhanaozen"],
        }
        r = assess_trip(trip, RG, KB, MITS)
        self.assertEqual(r["risk"], "red")
        self.assertIn("safe_alternative", r)
        self.assertEqual(r["safe_alternative"]["risk"], "green")
        self.assertIn("senek", r["safe_alternative"]["nodes"])

    def test_val_outputs_schema_shape(self):
        root = Path(__file__).resolve().parent.parent
        assess_rows = read_jsonl(root / "assess_val.jsonl")
        answer_rows = read_jsonl(root / "answers_val.jsonl")
        self.assertGreaterEqual(len(assess_rows), 50)
        self.assertGreaterEqual(len(answer_rows), 90)
        for row in assess_rows:
            self.assertIn(row["status"], ("ok", "insufficient_data"))
            self.assertIn(row["risk"], ("red", "yellow", "green", None))
        for row in answer_rows:
            self.assertIn("qid", row)
            self.assertIn("citations", row)
            self.assertIsInstance(row["abstained"], bool)

    def test_high_zoom_tiles_never_blank_even_offline(self):
        import os
        import main

        prev = os.environ.get("SAFETRIP_OFFLINE")
        os.environ["SAFETRIP_OFFLINE"] = "1"
        try:
            for z, x, y in ((14, 10522, 5979), (16, 42611, 23977)):
                resp = main.tile(z, x, y)
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.media_type, "image/jpeg")
                if hasattr(resp, "body") and resp.body:
                    self.assertGreater(len(resp.body), 400)
        finally:
            if prev is None:
                os.environ.pop("SAFETRIP_OFFLINE", None)
            else:
                os.environ["SAFETRIP_OFFLINE"] = prev

    def test_rescuer_login_sos_and_drone_mission_dispatch(self):
        import json
        import os
        import main

        targets = [
            main.ACTIVE_MISSION_FILE,
            main.DATA_DIR / "local" / "sos_dispatches.jsonl",
            main.LOCAL_MISSIONS_FILE,
            main.SEED_MARKER_FILE,
        ]
        backups = {p: (p.read_bytes() if p.exists() else None) for p in targets}
        prev_offline = os.environ.get("SAFETRIP_OFFLINE")
        prev_no_seed = os.environ.get("SAFETRIP_NO_SEED")
        os.environ["SAFETRIP_OFFLINE"] = "1"
        os.environ["SAFETRIP_NO_SEED"] = "1"
        try:
            self.assertTrue(main.api_auth_login(main.LoginForm(role="tourist", name="Алихан"))["ok"])
            self.assertTrue(main.api_auth_login(main.LoginForm(role="rescuer", name="ДЧС-112", code="1120"))["ok"])
            self.assertFalse(main.api_auth_login(main.LoginForm(role="rescuer", name="ДЧС-112", code="9999"))["ok"])

            sos = main.api_sos_send(main.SosForm(lat=43.415, lon=54.07, people=2, vehicle="Prado 4WD", water_l=5, incident="Нужна помощь"))
            self.assertTrue(sos["sent"])
            sos_list = main.api_rescue_sos()
            self.assertTrue(sos_list["ok"])
            self.assertTrue(any(a["id"] == sos["dispatch_id"] for a in sos_list["alerts"]))

            res = main.api_create_drone_mission(
                main.DroneMissionForm(
                    description="человек в черной футболке",
                    sos_id=sos["dispatch_id"],
                    target_lat=43.415,
                    target_lon=54.07,
                    rescuer="ДЧС-112",
                )
            )
            self.assertTrue(res["ok"])
            self.assertTrue(res["dispatched_to_drone"])
            self.assertTrue(main.ACTIVE_MISSION_FILE.exists())
            active = json.loads(main.ACTIVE_MISSION_FILE.read_text(encoding="utf-8"))
            self.assertEqual(active["description"], "человек в черной футболке")
            self.assertEqual(active["status"], "searching")

            st = main.api_drone_state()
            self.assertTrue(st["ok"])
            self.assertIsNotNone(st["active_mission"])
            self.assertEqual(st["active_mission"]["description"], "человек в черной футболке")
        finally:
            if prev_offline is None:
                os.environ.pop("SAFETRIP_OFFLINE", None)
            else:
                os.environ["SAFETRIP_OFFLINE"] = prev_offline
            if prev_no_seed is None:
                os.environ.pop("SAFETRIP_NO_SEED", None)
            else:
                os.environ["SAFETRIP_NO_SEED"] = prev_no_seed
            for p, content in backups.items():
                if content is None:
                    if p.exists():
                        p.unlink()
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(content)

    @unittest.skipUnless(
        (DATA / "models" / "gemma-3-270m-q4" / "model_q4.onnx_data").is_file(),
        "needs Gemma-3-270M weights (data/models/gemma-3-270m-q4/model_q4.onnx_data); see README",
    )
    def test_local_on_device_slm_runs_offline_with_guardrails(self):
        import os
        from safetrip.slm import get_local_slm

        prev_offline = os.environ.get("SAFETRIP_OFFLINE")
        os.environ["SAFETRIP_OFFLINE"] = "1"
        try:
            slm = get_local_slm()
            st = slm.status()
            self.assertTrue(st["available"])
            self.assertEqual(st["model_id"], "gemma-3-270m-it-q4")
            self.assertTrue(st["mobile_ready"])

            a = Assistant(RG, KB, use_slm=True)
            r = a.ask({"qid": "s1", "lang": "ru", "question": "Какие правила посещения Бекет-Ата?"})
            self.assertFalse(r["abstained"])
            self.assertEqual(r["citations"], ["kb:place:beket_ata#rules"])
            self.assertIn("slm", r)
            self.assertEqual(r["slm"]["model"], "gemma-3-270m-it-q4")

            r2 = a.ask({"qid": "s2", "lang": "ru", "question": "Какие часы работы у Бозжыры?"})
            self.assertTrue(r2["abstained"])
            self.assertEqual(r2["citations"], [])
            self.assertIn("slm", r2)
            self.assertFalse(r2["slm"]["used"])
        finally:
            if prev_offline is None:
                os.environ.pop("SAFETRIP_OFFLINE", None)
            else:
                os.environ["SAFETRIP_OFFLINE"] = prev_offline


if __name__ == "__main__":
    unittest.main()




class TestSlmTipFilter(unittest.TestCase):
    """The on-device model's tip: clean, grounded, never a dangling number (no weights needed)."""
    ANS = ("Маршрут Актау → Урочище Бозжыра: 300.0 км, около 555 мин (Актау → Жанаозен → Шопан-Ата → Урочище Бозжыра). "
           "Есть бездорожье (нужен 4WD) и участок без сотовой связи; не рекомендуется ехать одной машиной.")

    def nums(self):
        import re
        return set(re.findall(r"\d+", self.ANS + " как доехать до Бозжыры"))

    def test_cut_by_token_limit_is_trimmed_not_dropped(self):
        from safetrip.slm import pick_tip
        raw = "**Урочище Бозжыра (Маршрут Актау → Урочище Бозжыра)** -  300.0 км, около 555"
        tip = pick_tip(raw, self.nums())
        self.assertTrue(tip.endswith("300.0 км."), tip)
        self.assertNotIn("555", tip)

    def test_complete_sentence_kept(self):
        from safetrip.slm import pick_tip
        self.assertEqual(pick_tip("До Бозжыры 300 км по бездорожью, нужен 4WD.", self.nums()),
                         "До Бозжыры 300 км по бездорожью, нужен 4WD.")

    def test_invented_number_and_chatter_rejected(self):
        from safetrip.slm import pick_tip
        self.assertEqual(pick_tip("До Бозжыры 999 км.", self.nums()), "")
        self.assertEqual(pick_tip("Привет! Вот ответ.", self.nums()), "")
        self.assertEqual(pick_tip("", self.nums()), "")
