import unittest
from unittest.mock import MagicMock, Mock, patch

from sprunki_game_player import SprunkiGamePlayer


def _make_player():
    player = object.__new__(SprunkiGamePlayer)
    player.debugging_port = 9222
    player.ws_url = "ws://localhost:9222/devtools/page/CE88206D578B509CA687882CF8"
    return player


class CdpFullscreenFallbackTests(unittest.TestCase):
    def test_f11_happy_path_uses_find_game_browser_window_without_cdp_fallback(self):
        player = _make_player()
        fake_window = Mock()
        player._find_game_browser_window = Mock(return_value=fake_window)
        player.safe_activate_window = Mock(return_value=True)
        player.safe_maximize_window = Mock(return_value=True)
        player._get_foreground_window_title = Mock(
            return_value="Sprunke: Megaswap Phase 3 - Google Chrome"
        )
        player._set_fullscreen_via_cdp = Mock(return_value=True)

        with patch("sprunki_game_player.pyautogui.press") as mock_press, patch(
            "sprunki_game_player.time.sleep"
        ):
            ok = player.press_f11_for_game_fullscreen()

        self.assertTrue(ok)
        player._find_game_browser_window.assert_called_once()
        mock_press.assert_called_once_with("f11")
        player._set_fullscreen_via_cdp.assert_not_called()

    def test_empty_foreground_triggers_cdp_fullscreen_fallback(self):
        player = _make_player()
        fake_window = Mock()
        player._find_game_browser_window = Mock(return_value=fake_window)
        player.safe_activate_window = Mock(return_value=True)
        player.safe_maximize_window = Mock(return_value=True)
        player._get_foreground_window_title = Mock(return_value="")
        player._get_websocket_url = Mock(
            return_value="ws://localhost:9222/devtools/page/CE88206D578B509CA687882CF8"
        )

        sent_commands = []

        def fake_send_cdp(ws, cmd, timeout=10):
            sent_commands.append((cmd["method"], cmd.get("params")))
            if cmd["method"] == "Browser.getWindowForTarget":
                return {
                    "result": {
                        "windowId": 42,
                        "bounds": {"windowState": "maximized"},
                    }
                }
            if cmd["method"] == "Browser.setWindowBounds":
                return {"result": {}}
            if cmd["method"] == "Browser.getWindowBounds":
                return {"result": {"bounds": {"windowState": "fullscreen"}}}
            raise AssertionError(f"Unexpected CDP command: {cmd}")

        player._send_cdp_command = Mock(side_effect=fake_send_cdp)

        version_resp = Mock(status_code=200)
        version_resp.json.return_value = {
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/browser/abc-123"
        }
        fake_browser_ws = MagicMock()

        with patch("sprunki_game_player.pyautogui.press") as mock_press, patch(
            "sprunki_game_player.requests.get", return_value=version_resp
        ) as mock_get, patch(
            "sprunki_game_player.websocket.create_connection",
            return_value=fake_browser_ws,
        ) as mock_ws_connect, patch("sprunki_game_player.time.sleep"):
            ok = player.press_f11_for_game_fullscreen()

        self.assertTrue(ok)
        mock_press.assert_not_called()
        mock_get.assert_called_once_with("http://localhost:9222/json/version", timeout=5)
        mock_ws_connect.assert_called_once_with(
            "ws://localhost:9222/devtools/browser/abc-123", timeout=10
        )
        self.assertEqual(
            sent_commands,
            [
                (
                    "Browser.getWindowForTarget",
                    {"targetId": "CE88206D578B509CA687882CF8"},
                ),
                (
                    "Browser.setWindowBounds",
                    {"windowId": 42, "bounds": {"windowState": "fullscreen"}},
                ),
                ("Browser.getWindowBounds", {"windowId": 42}),
            ],
        )
        fake_browser_ws.close.assert_called_once()

    def test_no_safe_window_triggers_cdp_fallback(self):
        player = _make_player()
        player._find_game_browser_window = Mock(return_value=None)
        player._set_fullscreen_via_cdp = Mock(return_value=True)

        with patch("sprunki_game_player.pyautogui.press") as mock_press:
            ok = player.press_f11_for_game_fullscreen()

        self.assertTrue(ok)
        mock_press.assert_not_called()
        player._set_fullscreen_via_cdp.assert_called_once()

    def test_cdp_fallback_retries_normal_then_fullscreen_when_stuck_maximized(self):
        player = _make_player()
        player._get_websocket_url = Mock(
            return_value="ws://localhost:9222/devtools/page/TARGET123"
        )

        states = iter(["maximized", "fullscreen"])
        sent_commands = []

        def fake_send_cdp(ws, cmd, timeout=10):
            sent_commands.append((cmd["method"], cmd.get("params")))
            if cmd["method"] == "Browser.getWindowForTarget":
                return {"result": {"windowId": 7, "bounds": {"windowState": "maximized"}}}
            if cmd["method"] == "Browser.setWindowBounds":
                return {"result": {}}
            if cmd["method"] == "Browser.getWindowBounds":
                return {"result": {"bounds": {"windowState": next(states)}}}
            raise AssertionError(f"Unexpected CDP command: {cmd}")

        player._send_cdp_command = Mock(side_effect=fake_send_cdp)
        version_resp = Mock(status_code=200)
        version_resp.json.return_value = {
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/browser/xyz"
        }
        fake_browser_ws = MagicMock()

        with patch("sprunki_game_player.requests.get", return_value=version_resp), patch(
            "sprunki_game_player.websocket.create_connection",
            return_value=fake_browser_ws,
        ), patch("sprunki_game_player.time.sleep"):
            ok = player._set_fullscreen_via_cdp()

        self.assertTrue(ok)
        self.assertEqual(
            sent_commands,
            [
                ("Browser.getWindowForTarget", {"targetId": "TARGET123"}),
                ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "fullscreen"}}),
                ("Browser.getWindowBounds", {"windowId": 7}),
                ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "normal"}}),
                ("Browser.setWindowBounds", {"windowId": 7, "bounds": {"windowState": "fullscreen"}}),
                ("Browser.getWindowBounds", {"windowId": 7}),
            ],
        )
        fake_browser_ws.close.assert_called_once()

    def test_cdp_fallback_returns_false_on_error_and_closes_socket(self):
        player = _make_player()
        player._get_websocket_url = Mock(
            return_value="ws://localhost:9222/devtools/page/TARGET123"
        )
        player._send_cdp_command = Mock(
            side_effect=[
                {"result": {"windowId": 7, "bounds": {"windowState": "normal"}}},
                {"error": {"code": -32000, "message": "failed"}},
            ]
        )
        version_resp = Mock(status_code=200)
        version_resp.json.return_value = {
            "webSocketDebuggerUrl": "ws://localhost:9222/devtools/browser/xyz"
        }
        fake_browser_ws = MagicMock()

        with patch("sprunki_game_player.requests.get", return_value=version_resp), patch(
            "sprunki_game_player.websocket.create_connection",
            return_value=fake_browser_ws,
        ):
            ok = player._set_fullscreen_via_cdp()

        self.assertFalse(ok)
        fake_browser_ws.close.assert_called_once()

    def test_f11_triggers_cdp_fallback_without_second_f11_when_window_stays_maximized(self):
        player = _make_player()
        fake_window = Mock()
        player._find_game_browser_window = Mock(return_value=fake_window)
        player.safe_activate_window = Mock(return_value=True)
        player.safe_maximize_window = Mock(return_value=True)
        player._get_foreground_window_title = Mock(
            return_value="Sprunke: Megaswap Phase 3 - Google Chrome"
        )
        player._get_browser_window_state_via_cdp = Mock(return_value="maximized")
        player._set_fullscreen_via_cdp = Mock(return_value=True)

        with patch("sprunki_game_player.pyautogui.press") as mock_press, patch(
            "sprunki_game_player.time.sleep"
        ):
            ok = player.press_f11_for_game_fullscreen()

        self.assertTrue(ok)
        mock_press.assert_called_once_with("f11")
        player._get_browser_window_state_via_cdp.assert_called_once()
        player._set_fullscreen_via_cdp.assert_called_once()

    def test_f11_skips_cdp_fallback_when_cdp_confirms_fullscreen(self):
        player = _make_player()
        fake_window = Mock()
        player._find_game_browser_window = Mock(return_value=fake_window)
        player.safe_activate_window = Mock(return_value=True)
        player.safe_maximize_window = Mock(return_value=True)
        player._get_foreground_window_title = Mock(
            return_value="Sprunke: Megaswap Phase 3 - Google Chrome"
        )
        player._get_browser_window_state_via_cdp = Mock(return_value="fullscreen")
        player._set_fullscreen_via_cdp = Mock(return_value=True)

        with patch("sprunki_game_player.pyautogui.press") as mock_press, patch(
            "sprunki_game_player.time.sleep"
        ):
            ok = player.press_f11_for_game_fullscreen()

        self.assertTrue(ok)
        mock_press.assert_called_once_with("f11")
        player._get_browser_window_state_via_cdp.assert_called_once()
        player._set_fullscreen_via_cdp.assert_not_called()

    def test_click_fullscreen_cdp_uses_hash_independent_cocrea_selectors(self):
        player = _make_player()
        player._get_websocket_url = Mock(
            return_value="ws://localhost:9222/devtools/page/TARGET123"
        )
        captured_cmds = []

        def fake_send_cdp(ws, cmd, timeout=10):
            captured_cmds.append(cmd)
            return {
                "result": {
                    "result": {
                        "value": {
                            "success": True,
                            "method": "direct_click",
                            "candidate": "fullscreen",
                            "verified": True,
                            "successCriteria": ["gameContainerChange"],
                        }
                    }
                }
            }

        player._send_cdp_command = Mock(side_effect=fake_send_cdp)
        fake_ws = MagicMock()

        with patch(
            "sprunki_game_player.websocket.create_connection", return_value=fake_ws
        ):
            ok = player._click_fullscreen_button_cdp_only(wait_time=5)

        self.assertTrue(ok)
        self.assertEqual(len(captured_cmds), 1)
        expr = captured_cmds[0]["params"]["expression"]
        self.assertIn('[class*="style_gandi-player-actions-icon"]', expr)
        self.assertIn('[class*="style_gandi-player-actions-item"]', expr)
        self.assertIn('[class*="style_gandi-player-wrapper"]', expr)
        self.assertIn('[class*="style_stage-player"]', expr)
        for stale_hash in ("__uoqdH", "__WCs0P", "__0Xy7d"):
            self.assertNotIn(stale_hash, expr)
        fake_ws.close.assert_called_once()

    def test_click_run_cdp_prioritizes_hash_independent_run_button_selector(self):
        player = _make_player()
        player._get_websocket_url = Mock(
            return_value="ws://localhost:9222/devtools/page/TARGET123"
        )
        captured_cmds = []

        def fake_send_cdp(ws, cmd, timeout=10):
            captured_cmds.append(cmd)
            if cmd["method"] == "Runtime.evaluate":
                return {
                    "result": {
                        "result": {
                            "value": {
                                "success": True,
                                "method": "bounds_then_cdp_mouse",
                                "strategy": 'button[class*="style_run-button"]',
                                "x": 430.0,
                                "y": 506.0,
                            }
                        }
                    }
                }
            return {"result": {}}

        player._send_cdp_command = Mock(side_effect=fake_send_cdp)
        fake_ws = MagicMock()

        with patch(
            "sprunki_game_player.websocket.create_connection", return_value=fake_ws
        ), patch("sprunki_game_player.time.sleep"):
            ok = player._click_run_button_cdp_only()

        self.assertTrue(ok)
        eval_expr = captured_cmds[0]["params"]["expression"]
        self.assertNotIn(".style_run-button__VjFSY", eval_expr)
        self.assertLess(
            eval_expr.index('button[class*="style_run-button"]'),
            eval_expr.index("button.MuiButton-contained.MuiButton-containedPrimary"),
        )
        fake_ws.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
