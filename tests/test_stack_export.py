import unittest
from src.inspection.stack_export import tracks_mil, drill_points
from src.eda.client import Refusal


class TestTracksMil(unittest.TestCase):
    """多层板制造证据模块：Gerber 轨迹解析测试"""

    def test_tracks_mil_valid(self):
        valid_text = (
            "%FSLAX45Y45*%\n%MOMM*%\n%ADD13C,0.254*%\n"
            "G04 Track Start*\nG54D13*\n"
            "G01X2540Y-5080D02*\nG01X5080Y-5080D01*\n"
            "G01X5080Y-7620D01*\nG04 Track End*\nM02*"
        )
        res = tracks_mil(valid_text)
        self.assertEqual([r[:4] for r in res], [[1,-2,2,-2],[2,-2,2,-3]])
        for r in res:
            self.assertAlmostEqual(r[-1], 10)

    def test_tracks_mil_refusals(self):
        base = (
            "%FSLAX45Y45*%\n%MOMM*%\n%ADD13C,0.254*%\n"
            "G04 Track Start*\nG54D13*\n"
            "G01X2540Y-5080D02*\nG01X5080Y-5080D01*\nG04 Track End*\nM02*"
        )
        invalid_variants = [
            base.replace("%MOMM*%", "%MOIN*%"),  # 1. 混单位(英制)
            base.replace("G01X2540Y-5080D02*", ""),  # 2. 缺起点
            base.replace("%MOMM*%", "%MOMM*%\n%ADD13C,0.254*%"),  # 3. 重复孔径定义
            base.replace("G01X5080Y-5080D01*", "G01X5080Y-5080D01*\nG01X5080Y-5080D01*"),  # 4. 重复轨迹点
            base.replace("%MOMM*%", "%MOMM*%\n%LPC*%"),  # 5. 负片模式
            base.replace("G01X5080Y-5080D01*", "G91X5080Y-5080D01*"),  # 6. 相对坐标
            "",  # 7. 空文本
            base.replace("%FSLAX45Y45*%", ""),  # 8. 缺格式说明
            base.replace("%ADD13C,0.254*%", ""),  # 9. 缺孔径设定
            base.replace("G54D13*", ""),  # 10. 未选孔径直接画线
            base.replace("G04 Track End*", ""),  # 11. 缺结束标记
            base.replace("M02*", "")  # 12. 缺程序结束
        ]
        for i, text in enumerate(invalid_variants):
            with self.subTest(variant=i):
                with self.assertRaises(Refusal):
                    tracks_mil(text)


class TestDrillPoints(unittest.TestCase):
    """多层板制造证据模块：Excellon 钻孔解析测试"""

    def test_drill_points_valid(self):
        valid_text = (
            ";TYPE=PLATED\n;Layer: PTH_Through\nM48\n"
            "METRIC,LZ,0000.00000\nT01C0.30500\nT02C1.00000\n"
            "%\nG05\nG90\nT01\nX23.876Y-12.954\nT02\nX21.336Y-4.064\nM30"
        )
        res = drill_points(valid_text, vias=False)
        self.assertEqual(res, [[23.876,-12.954,.305],[21.336,-4.064,1.0]])
        via_text = valid_text.replace("PTH_Through", "PTH_Through_Via")
        self.assertEqual(drill_points(via_text, vias=True), res)
        with self.assertRaises(Refusal):
            drill_points(valid_text, vias=True)

    def test_drill_points_refusals(self):
        base = (
            ";TYPE=PLATED\n;Layer: PTH_Through\nM48\n"
            "METRIC,LZ,0000.00000\nT01C0.30500\n"
            "%\nG05\nG90\nT01\nX23.876Y-12.954\nM30"
        )
        invalid_variants = [
            base.replace("METRIC,LZ,0000.00000", "INCH,TZ,0000.00000"),  # 1. 混单位
            base.replace("T01C0.30500", "T01C0.30500\nT01C0.30500"),  # 2. 重复孔径
            base.replace("X23.876Y-12.954", "X23.876Y-12.954\nX23.876Y-12.954"),  # 3. 重复钻点
            base.replace(";TYPE=PLATED", ";TYPE=NON_PLATED"),  # 4. 非电镀孔
            base.replace("G90", "G91"),  # 5. 相对坐标
            base.replace("M48\n", ""),  # 6. 缺M48头文件
            base.replace("%\n", ""),  # 7. 缺头部结束符
            base.replace("G05\n", ""),  # 8. 缺G05钻孔模式
            base.replace("T01\n", ""),  # 9. 缺换刀指令
            base.replace("M30", ""),  # 10. 缺文件结束
            "",  # 11. 空文本
            base.replace("PTH_Through", "PTH_Through_Via")  # 12. 非预期钻表
        ]
        for i, text in enumerate(invalid_variants):
            with self.subTest(variant=i):
                with self.assertRaises(Refusal):
                    drill_points(text)
