"""Tests for Office agency queue statistics."""

import pytest
from office_os.agency.queue_stats import forecast, times


def test_forecast_basic():
    """Test forecast returns correct days at today's pace."""
    assert forecast(10, 5, 2) == 4.0


def test_forecast_no_jobs():
    """Test forecast with zero jobs returns zero."""
    assert forecast(0, 5, 2) == 0.0


def test_times_basic():
    """Test times generates correct bar chart per build."""
    assert times([10, 5, 0]) == [(10, "##"), (5, "#"), (0, "")]


def test_times_caps_bar():
    """Test times caps bar at 20 characters for dashboard."""
    assert times([100]) == [(100, "#" * 20)]
