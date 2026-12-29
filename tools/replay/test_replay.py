"""Automated tests for tools/replay (C++17 build, USB raw.jsonl, microSD CSV, and threshold sweep).

Run:  python3 -m unittest discover -s tools/replay -v
"""
import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import export_rows as exp
import replay as rp


def _usb_axle_line(t_ms, n, boot, node_id, slot, side, flags=0x03,
                   tL=35.0, tR=35.0, vL=1.2, vR=1.2, kL=3.0, kR=3.0, hfL=0.25, hfR=0.25):
    obj = {
        "type": "techbit_axle", "boot": boot, "n": n, "tMs": t_ms, "id": node_id,
        "slot": slot, "side": side, "flags": flags,
        "tL": tL, "tR": tR, "vL": vL, "vR": vR, "pkL": vL * 2.2, "pkR": vR * 2.2,
        "crL": 2.2, "crR": 2.2, "fL": 140, "fR": 140, "kL": kL, "kR": kR,
        "hfL": hfL, "hfR": hfR, "tonL": 2.0, "tonR": 2.0, "lowL": 0.4, "lowR": 0.4,
    }
    hh = (t_ms // 3600000) % 24
    mm = (t_ms // 60000) % 60
    ss = (t_ms // 1000) % 60
    return json.dumps({"t": f"2026-12-30T{hh:02d}:{mm:02d}:{ss:02d}.000+02:00", "line": json.dumps(obj)})


class ReplayToolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Compile the real C++17 binary against firmware/lib/TechBitRules/RuleEngine.cpp once
        cls.bin_path = rp.build_binary(force=True)

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="techbit_replay_test_")
        self.addCleanup(lambda: shutil.rmtree(self.tmp, ignore_errors=True))

    def _run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = rp.main(argv)
        return rc, out.getvalue(), err.getvalue()

    def test_usb_healthy_drive_produces_zero_alarms(self):
        sess = os.path.join(self.tmp, "usb_ok")
        os.makedirs(sess)
        with open(os.path.join(sess, "raw.jsonl"), "w", encoding="utf-8") as f:
            for i in range(90):
                t_ms = (i + 1) * 1000
                f.write(_usb_axle_line(t_ms, i + 1, 7, "C3_111111", 4, "B", vL=1.2, vR=1.25) + "\n")

        rc, out, err = self._run_cli([sess, "--truck"])
        self.assertEqual(rc, 0, err)
        parsed = rp.parse_replay_output(out)
        self.assertEqual(parsed["events_count"], 0)
        self.assertEqual(parsed["seconds_by_state"].get("YELLOW", 0), 0)
        self.assertEqual(parsed["seconds_by_state"].get("RED", 0), 0)
        self.assertEqual(parsed["seconds_by_state"].get("GREEN", 0), 90)

    def test_usb_fault_cfg_override_and_swap_sides(self):
        sess = os.path.join(self.tmp, "usb_fault")
        os.makedirs(sess)
        with open(os.path.join(sess, "raw.jsonl"), "w", encoding="utf-8") as f:
            # 30s healthy baseline, then 95s sustained right wheel vibration ratio (~2.3x) + bearing kurtosis
            for i in range(125):
                t_ms = (i + 1) * 1000
                if i < 30:
                    f.write(_usb_axle_line(t_ms, i + 1, 8, "C3_222222", 1, "B", vL=1.2, vR=1.25) + "\n")
                else:
                    f.write(_usb_axle_line(
                        t_ms, i + 1, 8, "C3_222222", 1, "B",
                        vL=1.2, vR=2.8, kL=3.0, kR=6.2, hfL=0.25, hfR=0.82
                    ) + "\n")

        # Strict config catches T1-R
        strict_cfg = json.dumps({
            "vehicle_class": "truck", "vib_warn_ratio": 1.8, "yellow_confirm_sec": 15,
            "baseline_min_samples": 15,
        })
        rc, out, err = self._run_cli([sess, "--cfg", strict_cfg])
        self.assertEqual(rc, 0, err)
        parsed = rp.parse_replay_output(out)
        self.assertGreater(parsed["events_count"], 0)
        self.assertTrue(any(ev["wheel"] == "T1-R" for ev in parsed["events"]), out)

        # --swap-sides must flip the detected wheel from T1-R to T1-L on dual-channel side=B too!
        rc_sw, out_sw, err_sw = self._run_cli([sess, "--swap-sides", "--cfg", strict_cfg])
        self.assertEqual(rc_sw, 0, err_sw)
        parsed_sw = rp.parse_replay_output(out_sw)
        self.assertTrue(any(ev["wheel"] == "T1-L" for ev in parsed_sw["events"]), out_sw)

        # Relaxed thresholds suppress the driver alarm cleanly
        relaxed_cfg = json.dumps({
            "vehicle_class": "truck", "vib_warn_ratio": 5.0, "vib_warn_rms": 10.0,
            "kurtosis_warn": 12.0, "hf_energy_warn": 0.94, "z_score_warn": 9.5,
            "yellow_confirm_sec": 120,
        })
        rc_rl, out_rl, err_rl = self._run_cli([sess, "--cfg", relaxed_cfg])
        self.assertEqual(rc_rl, 0, err_rl)
        parsed_rl = rp.parse_replay_output(out_rl)
        self.assertEqual(parsed_rl["seconds_by_state"].get("YELLOW", 0), 0)
        self.assertEqual(parsed_rl["seconds_by_state"].get("RED", 0), 0)

    def test_sd_s3_master_root_autodiscovery_v1_1_unset_clock_and_truncated_row(self):
        sd_root = os.path.join(self.tmp, "sd_v11")
        log_dir = os.path.join(sd_root, "techbit", "log_000")
        os.makedirs(log_dir)
        hdr = (
            "utc_iso,uptime_ms,severity,wheel_code,node_id,slot,from_trailer,"
            "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
            "side,crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,"
            "moving_l,moving_r,silent_l,silent_r,reason\n"
        )
        # Older boot 5 (should be ignored in favor of boot 42)
        with open(os.path.join(log_dir, "telemetry_b00005.csv"), "w", encoding="utf-8") as f:
            f.write(hdr)
            f.write("1970-01-01T00:00:00Z,1000,GREEN,OK,C3_000001,4,1,0.0,0.0,1.0,1.0,120,120,0x03,B,2.1,2.1,3.0,3.0,0.2,0.2,0.1,0.1,1,1,0,0,NORMAL\n")

        # Newer boot 42 with unset 1970 clock and truncated power-loss final line
        with open(os.path.join(log_dir, "telemetry_b00042.csv"), "w", encoding="utf-8") as f:
            f.write(hdr)
            for i in range(40):
                up = (i + 1) * 1000
                f.write(
                    f"1970-01-01T00:00:00Z,{up},GREEN,OK,C3_AAAAAA,4,1,"
                    f"0.0,0.0,1.15,1.20,140,145,0x03,B,2.2,2.2,3.0,3.1,0.25,0.26,0.2,0.3,1,1,0,0,NORMAL\n"
                )
            f.write("1970-01-01T00:00:00Z,41000,GRE")

        rc, out, err = self._run_cli([sd_root, "--truck"])
        self.assertEqual(rc, 0, err)
        self.assertIn("telemetry_b00042.csv", err)
        parsed = rp.parse_replay_output(out)
        self.assertEqual(parsed["seconds_by_state"].get("GREEN", 0), 40)
        self.assertEqual(parsed["events_count"], 0)

    def test_sd_s3_master_v1_paired_single_sensor_nodes_detect_asymmetry(self):
        csv_path = os.path.join(self.tmp, "telemetry_b00018.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(
                "utc_iso,uptime_ms,severity,wheel_code,node_id,slot,from_trailer,"
                "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
                "side,crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,"
                "moving_l,moving_r,silent_l,silent_r,reason\n"
            )
            for i in range(60):
                up = (i + 1) * 1000
                v_right = 1.2 if i < 20 else 3.2
                k_right = 3.0 if i < 20 else 6.8
                hf_right = 0.25 if i < 20 else 0.85
                f.write(f"2026-12-30T10:00:{i % 60:02d}Z,{up},GREEN,OK,C3_100001,1,0,0.0,0.0,1.15,1.15,140,140,0xA1,L,2.2,2.2,3.0,3.0,0.25,0.25,0.2,0.0,1,0,0,0,NORMAL\n")
                f.write(f"2026-12-30T10:00:{i % 60:02d}Z,{up},GREEN,OK,C3_100002,1,0,0.0,0.0,{v_right:.2f},{v_right:.2f},180,180,0xA1,R,2.8,2.8,{k_right:.1f},{k_right:.1f},{hf_right:.2f},{hf_right:.2f},2.0,0.0,1,0,0,0,NORMAL\n")

        cfg = json.dumps({"vehicle_class": "truck", "yellow_confirm_sec": 10, "baseline_min_samples": 15})
        rc, out, err = self._run_cli([csv_path, "--cfg", cfg])
        self.assertEqual(rc, 0, err)
        parsed = rp.parse_replay_output(out)
        self.assertTrue(any(ev["wheel"] == "T1-R" for ev in parsed["events"]), out)

    def test_sd_main_module_v2_two_axles_same_node_id_no_collision_and_red_alarm(self):
        csv_path = os.path.join(self.tmp, "telemetry_v2_b00077.csv")
        with open(csv_path, "w", encoding="utf-8") as f:
            f.write(
                "utc_iso,uptime_ms,vin_v,cjc_l_c,cjc_r_c,severity,wheel_code,node_id,slot,from_trailer,"
                "temp_l_c,temp_r_c,vib_l_mms,vib_r_mms,freq_l_hz,freq_r_hz,flags,"
                "crest_l,crest_r,kurt_l,kurt_r,hf_l,hf_r,z_l,z_r,moving_l,moving_r,silent_l,silent_r,reason\n"
            )
            for i in range(40):
                up = (i + 1) * 1000
                t_hot = 42.0 if i < 10 else 112.0
                # Both axles carry the same board node_id M2_AABBCC on slots 4 and 5
                f.write(f"2026-12-30T11:00:{i % 60:02d}Z,{up},24.2,28.0,28.0,GREEN,OK,M2_AABBCC,4,1,41.0,42.0,1.1,1.1,140,140,0x03,2.2,2.2,3.0,3.0,0.2,0.2,0.2,0.2,1,1,0,0,NORMAL\n")
                f.write(f"2026-12-30T11:00:{i % 60:02d}Z,{up},24.2,28.0,28.0,GREEN,OK,M2_AABBCC,5,1,{t_hot:.1f},43.0,1.1,1.1,140,140,0x03,2.2,2.2,3.0,3.0,0.2,0.2,0.2,0.2,1,1,0,0,NORMAL\n")

        lines, _ = exp.export_rows([csv_path])
        node_ids = {ln.split(",")[2] for ln in lines}
        self.assertEqual(len(node_ids), 2)  # Slots 4 and 5 got distinct hex IDs!

        cfg = json.dumps({"vehicle_class": "truck", "temp_rules_enabled": True, "red_confirm_sec": 5})
        rc, out, err = self._run_cli([csv_path, "--cfg", cfg])
        self.assertEqual(rc, 0, err)
        parsed = rp.parse_replay_output(out)
        self.assertGreater(parsed["seconds_by_state"].get("RED", 0), 0, out)
        self.assertTrue(any(ev["wheel"] == "P3-L" and ev["severity"] == "RED" for ev in parsed["events"]), out)

    def test_sweep_truck_runs_all_presets_and_prints_table(self):
        sess = os.path.join(self.tmp, "sweep_ok")
        os.makedirs(sess)
        with open(os.path.join(sess, "raw.jsonl"), "w", encoding="utf-8") as f:
            for i in range(40):
                f.write(_usb_axle_line((i + 1) * 1000, i + 1, 9, "C3_333333", 4, "B", vL=1.2, vR=1.3) + "\n")

        rc, out, err = self._run_cli([sess, "--sweep-truck"])
        self.assertEqual(rc, 0, err)
        self.assertIn("Базовий (фура)", out)
        self.assertIn("Консервативний", out)
        self.assertIn("cfg {", out)

    def test_powershell_quote_stripped_cfg_and_cfg_file_supported(self):
        # PowerShell 5.1 strips inner double quotes when passing '{"vehicle_class":"truck",...}'
        repaired = rp.merge_cfg_json(
            "{vehicle_class:truck,vib_warn_ratio:1.8,temp_rules_enabled:false,yellow_confirm_sec:20}"
        )
        self.assertEqual(
            json.loads(repaired),
            {"vehicle_class": "truck", "vib_warn_ratio": 1.8, "temp_rules_enabled": False, "yellow_confirm_sec": 20},
        )
        cfg_file = os.path.join(self.tmp, "truck_cfg.json")
        with open(cfg_file, "w", encoding="utf-8") as f:
            json.dump({"vib_warn_ratio": 2.3}, f)
        merged = rp.merge_cfg_json(cfg_file, truck=True)
        self.assertEqual(json.loads(merged), {"vib_warn_ratio": 2.3, "vehicle_class": "truck"})


if __name__ == "__main__":
    unittest.main()
