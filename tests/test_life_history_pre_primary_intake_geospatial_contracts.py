import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "seed" / "life_history"

class TestPrePrimaryIntakeAndGeospatialContracts(unittest.TestCase):
    def load(self, name):
        return json.loads((BASE / name).read_text(encoding="utf-8"))

    def test_intake_separates_three_times_and_knowledge_perspectives(self):
        data = self.load("pre_primary_memory_intake_protocol.json")
        fields = data["required_separation"]
        for field in ("event_time", "acquired_time", "recorded_time", "knowledge_holder", "original_witness"):
            self.assertIn(field, fields)
        self.assertIn("SUBJECT_LEARNED_LATER", data["knowledge_perspectives"])
        self.assertIn("PROJECT_RETRIEVED", data["knowledge_perspectives"])

    def test_intake_preserves_unknowns_and_does_not_invent_memories(self):
        data = self.load("pre_primary_memory_intake_protocol.json")
        self.assertEqual(data["current_state"]["verified_childhood_events"], 0)
        self.assertIn("空采集槽保持UNKNOWN", data["privacy_and_batch_rules"]["rules"])

    def test_intake_requires_atomic_claims_and_source_independence(self):
        data = self.load("pre_primary_memory_intake_protocol.json")
        self.assertGreaterEqual(len(data["atomic_claim_pipeline"]), 5)
        self.assertIn("DERIVED_FROM_SAME_SOURCE", data["source_independence"]["levels"])

    def test_intake_preserves_conflicts_and_parallel_causality(self):
        data = self.load("pre_primary_memory_intake_protocol.json")
        self.assertIn("CONFLICTING_ACCOUNTS", data["event_reconstruction"]["output_buckets"])
        self.assertTrue(any("时间先后不等于因果" in x for x in data["event_reconstruction"]["temporal_rules"]))

    def test_geospatial_prefers_google_maps_as_reference_only(self):
        data = self.load("geospatial_place_context_capture.json")
        providers = {x["provider"]: x for x in data["map_provider_policy"]["providers"]}
        self.assertIn("Google Maps", providers)
        self.assertEqual(providers["Google Maps"]["status"], "REFERENCE_ONLY_NOT_YET_VERIFIED")

    def test_village_candidate_has_no_unverified_precise_geometry(self):
        data = self.load("geospatial_place_context_capture.json")
        village = next(x for x in data["known_place_candidates"] if x["canonical_name"] == "贾村村")
        self.assertIsNone(village["geometry"])
        self.assertEqual(village["geometry_type"], "UNKNOWN")
        self.assertEqual(village["place_entity_id"], None)

    def test_township_coordinate_is_not_misrepresented_as_village_coordinate(self):
        data = self.load("geospatial_place_context_capture.json")
        township = next(x for x in data["known_place_candidates"] if x["canonical_name"] == "复兴镇")
        self.assertEqual(township["geometry"]["precision"], "TOWNSHIP_LEVEL_REFERENCE_ONLY")
        self.assertEqual(township["google_maps_reference_status"], "NOT_CROSS_CHECKED")

    def test_map_location_does_not_prove_subject_visit(self):
        data = self.load("geospatial_place_context_capture.json")
        rules = data["visit_and_route_evidence"]["rules"]
        self.assertTrue(any("地点实体存在与主体访问是两类独立事实" in x for x in rules))
        self.assertEqual(data["current_state"]["confirmed_subject_visits"], 0)

    def test_geospatial_temporal_and_privacy_controls_exist(self):
        data = self.load("geospatial_place_context_capture.json")
        self.assertTrue(any("历史时期地图" in x for x in data["map_provider_policy"]["rules"]))
        self.assertTrue(any("RESTRICTED" in x for x in data["privacy_rules"]))

    def test_historical_administrative_timeline_covers_merger_and_restoration(self):
        data = self.load("geospatial_place_context_capture.json")
        years = {item["date"] for item in data["administrative_history_timeline"]}
        self.assertIn("2007-11", years)
        self.assertIn("2009", years)
        self.assertIn("2010-11", years)

    def test_historical_subarea_names_remain_candidates_without_geometry(self):
        data = self.load("geospatial_place_context_capture.json")
        names = {"花院子", "寨上", "下坎土"}
        candidates = {item["canonical_name"]: item for item in data["known_place_candidates"]}
        self.assertTrue(names.issubset(candidates))
        for name in names:
            self.assertIsNone(candidates[name]["geometry"])
            self.assertIsNone(candidates[name]["place_entity_id"])

    def test_google_maps_links_are_references_not_verification(self):
        data = self.load("geospatial_place_context_capture.json")
        self.assertIn("google.com/maps", data["map_reference_urls"]["google_maps_village"])
        self.assertEqual(data["current_state"]["google_maps_visual_review"], "NOT_PERFORMED_LINKS_ADDED_FOR_MANUAL_REFERENCE")

    def test_historical_township_name_and_current_town_status_are_separated(self):
        data = self.load("geospatial_place_context_capture.json")
        dates = {item["date"]: item for item in data["administrative_history_timeline"]}
        self.assertIn("1992-10", dates)
        self.assertIn("2011-12-30", dates)
        self.assertIn("乡", dates["1992-10"]["event"])
        self.assertIn("设镇", dates["2011-12-30"]["event"])

    def test_geospatial_feature_layers_keep_scales_and_geometry_unknown(self):
        data = self.load("geospatial_place_context_capture.json")
        layers = {x["layer_id"]: x for x in data["geographic_feature_layers"]["layers"]}
        self.assertEqual(len(layers), 4)
        transport = layers["GEO-LAYER-TRANSPORT-CURRENT-CANDIDATES"]["features"]
        self.assertEqual({x["name"] for x in transport}, {"326国道", "杭瑞高速公路（G56）"})
        self.assertTrue(all(x["geometry"] is None for x in transport))
        self.assertTrue(all(x["historical_status"] == "NOT_ESTABLISHED_FOR_2001_2007" for x in transport))

    def test_township_terrain_and_school_context_is_not_projected_to_subject(self):
        data = self.load("geospatial_place_context_capture.json")
        layer = next(x for x in data["geographic_feature_layers"]["layers"] if x["layer_id"] == "GEO-LAYER-TOWNSHIP-REGIONAL-CONTEXT")
        self.assertTrue(all(x["geometry"] is None for x in layer["features"]))
        self.assertTrue(all(("不得" in x["note"]) or ("不能" in x["note"]) for x in layer["features"]))

    def test_neighboring_villages_are_candidates_without_boundary_geometry(self):
        data = self.load("geospatial_place_context_capture.json")
        layer = next(x for x in data["geographic_feature_layers"]["layers"] if x["layer_id"] == "GEO-LAYER-NEIGHBOR-VILLAGE-CANDIDATES")
        self.assertEqual(len(layer["features"]), 14)
        self.assertTrue(all(x["geometry"] is None for x in layer["features"]))

    def test_historical_map_acquisition_tasks_are_explicit_and_uncompleted(self):
        data = self.load("geospatial_place_context_capture.json")
        tasks = data["historical_map_acquisition_queue"]
        self.assertEqual(len(tasks), 6)
        self.assertTrue(all(x["status"] in {"NOT_ACQUIRED", "NOT_PERFORMED"} for x in tasks))

    def test_current_transport_sources_do_not_claim_childhood_road_history(self):
        data = self.load("geospatial_place_context_capture.json")
        self.assertTrue(any("不得作为2001—2007年道路记忆" in x for x in data["historical_mapping_warning"]))
        self.assertEqual(data["current_state"]["verified_road_geometries"], 0)

if __name__ == "__main__":
    unittest.main()
