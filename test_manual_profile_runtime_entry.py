import threading
import unittest
from unittest.mock import Mock, patch

from placement_verifier import OperationStatus, PlacementSnapshot
from sprunki_game_player import SprunkiGamePlayer
from workflow_quality import PASS, QualityGateResult


def _make_player():
    player = object.__new__(SprunkiGamePlayer)
    player.stop_event = threading.Event()
    player._operation_counter = 0
    player._active_operation_context = None
    player._physical_input_context = None
    player.obs_controller = None
    player.entry_strategy = {"selected": None, "tested": [], "verification": "UNKNOWN"}
    player._manual_profile_resolution_error = None
    player._manual_profile_replay_failure_code = None
    player.last_setup_result = None
    player.characters_available = False
    player.putted_chars_available = False
    player.empty_board_baseline = {"characters": None, "putted": None}
    player.config = {
        "currentUrl": "https://www.cocrea.world/@mellyied/UntitledProject35e",
        "layout": {
            "icons": [{"index": 0, "x": 481, "y": 813}],
            "slots": [{"index": 0, "x": 180, "y": 541}],
        },
    }
    return player


def _manual_profile():
    return {
        "version": 2,
        "canonicalUrl": "https://www.cocrea.world/@mellyied/UntitledProject35e",
        "prepareActions": [{"type": "click", "x": 1077, "y": 416}],
        "layout": {
            "icons": [{"index": 0, "x": 481, "y": 813}],
            "slots": [{"index": 0, "x": 180, "y": 541}],
        },
    }


class ManualProfileRuntimeEntryTests(unittest.TestCase):
    def test_setup_game_environment_skips_vm_scan_when_manual_profile_has_layout(self):
        player = _make_player()
        profile = _manual_profile()
        player.force_clear_chrome_data = Mock()
        player.navigate_and_prepare_game = Mock(return_value=True)
        player.verify_cdp_ready = Mock(return_value=True)
        player._resolve_manual_profile = Mock(return_value=(profile, "tracker:745@1#824"))
        player.replay_manual_prepare_actions = Mock(return_value=True)
        player.setup_dual_verification_system = Mock(return_value=True)
        player.start_batch_verification_session = Mock(return_value=False)
        player.prepare_game_for_playing = Mock()
        player.verify_playable_runtime_entry = Mock(
            return_value=QualityGateResult.failure("no_slots", message="no slots")
        )
        player._capture_stable_placement_snapshot = Mock(
            return_value=PlacementSnapshot(1.0, characters_count=0, putted_count=0)
        )
        player.cleanup_chrome_complete = Mock()
        player._cleanup_stable_sample_count = Mock(return_value=1)

        with patch("sprunki_game_player.time.sleep", return_value=None):
            ok = player.setup_game_environment(first_setup=True)

        self.assertTrue(ok)
        player.verify_playable_runtime_entry.assert_not_called()
        self.assertEqual(player.entry_strategy["verification"], PASS)
        self.assertEqual(player.entry_strategy["runtimeState"]["source"], "manual_profile")
        self.assertEqual(player.entry_strategy["runtimeState"]["slots"], 1)

    def test_restart_game_skips_vm_scan_when_manual_profile_has_layout(self):
        player = _make_player()
        profile = _manual_profile()
        player._resolve_manual_profile = Mock(return_value=(profile, "tracker:745@1#824"))
        player._execute_rerun_button_click = Mock(
            return_value=(True, {"gestureSuccess": True})
        )
        player.replay_manual_prepare_actions = Mock(return_value=True)
        player._refresh_after_recovery = Mock(return_value=True)
        player.prepare_game_for_playing = Mock()
        player.verify_playable_runtime_entry = Mock(
            return_value=QualityGateResult.failure("no_slots", message="no slots")
        )
        player._capture_stable_placement_snapshot = Mock(
            return_value=PlacementSnapshot(1.0, characters_count=0, putted_count=0)
        )
        player._classify_cleanup_board = Mock(
            return_value=("CLEAN", {"reason": "empty"})
        )
        player._polos_reliability = Mock(return_value=False)
        player._touch_watchdog_progress = Mock()
        player._close_remove_cdp_session = Mock()

        with patch("sprunki_game_player.time.sleep", return_value=None):
            result = player.restart_game_to_initial_state(use_cdp=False)

        self.assertEqual(result.status, OperationStatus.RECOVERED)
        self.assertTrue(result.details["entryFlowVerified"])
        player.verify_playable_runtime_entry.assert_not_called()
        self.assertEqual(player.entry_strategy["verification"], PASS)

    def test_helper_falls_back_to_vm_scan_without_manual_layout(self):
        player = _make_player()
        player.config = {}
        expected = QualityGateResult.failure("no_slots", message="no slots")
        player.verify_playable_runtime_entry = Mock(return_value=expected)

        res_none = player._verify_runtime_entry_with_manual_profile(None, None)
        res_empty = player._verify_runtime_entry_with_manual_profile(
            {"layout": {"icons": [], "slots": []}}, "tracker:1"
        )

        self.assertEqual(res_none.failure_code, "no_slots")
        self.assertEqual(res_empty.failure_code, "no_slots")
        self.assertEqual(player.verify_playable_runtime_entry.call_count, 2)


if __name__ == "__main__":
    unittest.main()
