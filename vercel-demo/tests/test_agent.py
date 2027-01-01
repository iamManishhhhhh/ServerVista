import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent" / "src"))
from servervista_agent import cli


class NetworkCollectionTests(unittest.TestCase):
    def test_network_rates_are_aggregate_counter_deltas(self):
        cli._last_network_sample = None
        network = types.SimpleNamespace(bytes_recv=1_000_000, bytes_sent=500_000)
        with (
            patch.object(cli.psutil, "cpu_percent", return_value=12.0),
            patch.object(cli.psutil, "virtual_memory", return_value=types.SimpleNamespace(
                percent=40.0, used=4_000, available=6_000, total=10_000)),
            patch.object(cli.psutil, "disk_usage", return_value=types.SimpleNamespace(
                percent=30.0, used=3_000, total=10_000)),
            patch.object(cli.psutil, "net_io_counters", return_value=network),
            patch.object(cli.psutil, "boot_time", return_value=0),
            patch.object(cli.time, "time", return_value=100),
            patch.object(cli.time, "monotonic", side_effect=[10, 20]),
        ):
            first = cli.collect_reading()
            network.bytes_recv += 2_500_000
            network.bytes_sent += 1_250_000
            second = cli.collect_reading()

        self.assertIsNone(first["network_download_mbps"])
        self.assertIsNone(first["network_upload_mbps"])
        self.assertEqual(second["network_download_mbps"], 2.0)
        self.assertEqual(second["network_upload_mbps"], 1.0)
        self.assertEqual(second["network_bytes_received"], 3_500_000)
        self.assertEqual(second["network_bytes_sent"], 1_750_000)


if __name__ == "__main__":
    unittest.main()
