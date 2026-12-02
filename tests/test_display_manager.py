"""Display manager separates positioning from visibility."""
import pytest
from unittest.mock import MagicMock, patch
from presentation.display_manager import move_window_to_screen


def test_move_window_does_not_call_fullscreen():
    window = MagicMock()
    window.windowHandle.return_value = MagicMock()

    with patch("presentation.display_manager.QGuiApplication.screens") as mock_screens:
        screen = MagicMock()
        screen.geometry.return_value = MagicMock(x=0, y=0, width=1920, height=1080)
        mock_screens.return_value = [screen]

        result = move_window_to_screen(window, 0)

        assert result is True
        # The fix: showFullScreen must NOT be called by the move function
        window.showFullScreen.assert_not_called()
        window.setGeometry.assert_called_once()