#!/usr/bin/env python3
"""Генерує 3D-моделі STEP AP214 для деталей основного модуля без штатних моделей KiCad:

  - ESP32-S3-WROOM-1U.step
  - USB_C_Receptacle_G-Switch_GT-USB-7051A.step
  - microSD_HC_Molex_47219-2001.step
  - SW_Push_1P1T_XKB_TS-1187A.step
  - Fuse_Littelfuse-NANO2-452.step

Пише у kicad/main_module_v2/3dmodels/. Чистий Python без сторонніх бібліотек.
Конвенція координат KiCad STEP: X_step = X_fp, Y_step = -Y_fp, Z_step = Z_up (мм).
"""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.normpath(os.path.join(HERE, "..", "kicad", "main_module_v2", "3dmodels"))


class StepBuilder:
    """Простий генератор валідних багатотілових кольорових моделей STEP AP214 (мм)."""

    def __init__(self, name):
        self.name = name
        self.lines = []
        self.n = 0
        self.solids = []
        self.styles = []
        self.color_cache = {}
        self._init_header()

    def add(self, text):
        self.n += 1
        self.lines.append(f"#{self.n} = {text};")
        return self.n

    def _init_header(self):
        self.ctx_app = self.add("APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#2)")
        self.app_ctx = self.add("APPLICATION_CONTEXT('core data for automotive mechanical design processes')")
        # перепишемо посилання #1 після створення #2, щоб було точно #2
        self.lines[0] = f"#1 = APPLICATION_PROTOCOL_DEFINITION('international standard','automotive_design',2000,#{self.app_ctx});"
        self.pds = self.add("PRODUCT_DEFINITION_SHAPE('','',#5)")
        self.pd = self.add("PRODUCT_DEFINITION('design','',#6,#9)")
        self.pdf = self.add("PRODUCT_DEFINITION_FORMATION('','',#7)")
        self.prod = self.add(f"PRODUCT('{self.name}','{self.name}','',(#8))")
        self.pctx = self.add(f"PRODUCT_CONTEXT('',#2,'mechanical')")
        self.pdctx = self.add(f"PRODUCT_DEFINITION_CONTEXT('part definition',#2,'design')")
        self.lines[2] = f"#{self.pds} = PRODUCT_DEFINITION_SHAPE('','',#{self.pd});"
        self.lines[3] = f"#{self.pd} = PRODUCT_DEFINITION('design','',#{self.pdf},#{self.pdctx});"
        self.lines[4] = f"#{self.pdf} = PRODUCT_DEFINITION_FORMATION('','',#{self.prod});"
        self.lines[5] = f"#{self.prod} = PRODUCT('{self.name}','{self.name}','',(#{self.pctx}));"
        self.lines[6] = f"#{self.pctx} = PRODUCT_CONTEXT('',#2,'mechanical');"
        self.lines[7] = f"#{self.pdctx} = PRODUCT_DEFINITION_CONTEXT('part definition',#{self.app_ctx},'design');"

        # Placeholder для ADVANCED_BREP_SHAPE_REPRESENTATION і контексту одиниць
        self.shape_rep_id = self.add("PLACEHOLDER_SHAPE_REP")
        self.add(f"SHAPE_DEFINITION_REPRESENTATION(#{self.pds},#{self.shape_rep_id})")
        self.origin_pt = self.add("CARTESIAN_POINT('',(0.,0.,0.))")
        self.dir_z = self.add("DIRECTION('',(0.,0.,1.))")
        self.dir_x = self.add("DIRECTION('',(1.,0.,0.))")
        self.root_ax = self.add(f"AXIS2_PLACEMENT_3D('',#{self.origin_pt},#{self.dir_z},#{self.dir_x})")

        # Контекст: міліметри
        self.len_unit = self.add("( LENGTH_UNIT() NAMED_UNIT(*) SI_UNIT(.MILLI.,.METRE.) )")
        self.ang_unit = self.add("( NAMED_UNIT(*) PLANE_ANGLE_UNIT() SI_UNIT($,.RADIAN.) )")
        self.sol_unit = self.add("( NAMED_UNIT(*) SI_UNIT($,.STERADIAN.) SOLID_ANGLE_UNIT() )")
        self.uncert_id = self.add(f"UNCERTAINTY_MEASURE_WITH_UNIT(LENGTH_MEASURE(1.E-07),#{self.len_unit},'distance_accuracy_value','confusion accuracy')")
        self.geom_ctx = self.add(
            f"( GEOMETRIC_REPRESENTATION_CONTEXT(3) GLOBAL_UNCERTAINTY_ASSIGNED_CONTEXT((#{self.uncert_id})) "
            f"GLOBAL_UNIT_ASSIGNED_CONTEXT((#{self.len_unit},#{self.ang_unit},#{self.sol_unit})) "
            f"REPRESENTATION_CONTEXT('Context #1','3D Context with UNIT and UNCERTAINTY') )"
        )
        self.add(f"PRODUCT_RELATED_PRODUCT_CATEGORY('part',$,(#{self.prod}))")

    def _color_style(self, rgb):
        key = tuple(round(v, 4) for v in rgb)
        if key not in self.color_cache:
            c = self.add(f"COLOUR_RGB('',{key[0]},{key[1]},{key[2]})")
            fac = self.add(f"FILL_AREA_STYLE_COLOUR('',#{c})")
            fas = self.add(f"FILL_AREA_STYLE('',(#{fac}))")
            ssfa = self.add(f"SURFACE_STYLE_FILL_AREA(#{fas})")
            sss = self.add(f"SURFACE_SIDE_STYLE('',(#{ssfa}))")
            ssu = self.add(f"SURFACE_STYLE_USAGE(.BOTH.,#{sss})")
            psa = self.add(f"PRESENTATION_STYLE_ASSIGNMENT((#{ssu}))")
            self.color_cache[key] = psa
        return self.color_cache[key]

    def _pt(self, x, y, z):
        return self.add(f"CARTESIAN_POINT('',({x:.4f},{y:.4f},{z:.4f}))")

    def _dir(self, x, y, z):
        return self.add(f"DIRECTION('',({x:.4f},{y:.4f},{z:.4f}))")

    def _line_edge(self, v1, v2, p1, p2):
        dx, dy, dz = p2[0] - p1[0], p2[1] - p1[1], p2[2] - p1[2]
        ln = (dx * dx + dy * dy + dz * dz) ** 0.5
        cp = self._pt(*p1)
        dr = self._dir(dx / ln, dy / ln, dz / ln)
        vec = self.add(f"VECTOR('',#{dr},1.)")
        line = self.add(f"LINE('',#{cp},#{vec})")
        return self.add(f"EDGE_CURVE('',#{v1},#{v2},#{line},.T.)")

    def _plane_face(self, edge_orient_pairs, origin, normal, ref_dir, psa):
        oes = [self.add(f"ORIENTED_EDGE('',*,*,#{ec},{'.T.' if sense else '.F.'})") for ec, sense in edge_orient_pairs]
        el = self.add(f"EDGE_LOOP('',({','.join(f'#{o}' for o in oes)}))")
        fb = self.add(f"FACE_BOUND('',#{el},.T.)")
        op = self._pt(*origin)
        nd = self._dir(*normal)
        rd = self._dir(*ref_dir)
        ax = self.add(f"AXIS2_PLACEMENT_3D('',#{op},#{nd},#{rd})")
        pl = self.add(f"PLANE('',#{ax})")
        af = self.add(f"ADVANCED_FACE('',(#{fb}),#{pl},.T.)")
        si = self.add(f"STYLED_ITEM('color',(#{psa}),#{af})")
        self.styles.append(si)
        return af

    def add_box_fp(self, x0, x1, y_fp0, y_fp1, z0, z1, rgb):
        """Прямокутний паралелепіпед у координатах футпринта (Y інвертується для STEP)."""
        y0, y1 = min(-y_fp0, -y_fp1), max(-y_fp0, -y_fp1)
        x0, x1 = min(x0, x1), max(x0, x1)
        z0, z1 = min(z0, z1), max(z0, z1)
        psa = self._color_style(rgb)

        pts = {
            (0, 0, 0): (x0, y0, z0), (1, 0, 0): (x1, y0, z0),
            (1, 1, 0): (x1, y1, z0), (0, 1, 0): (x0, y1, z0),
            (0, 0, 1): (x0, y0, z1), (1, 0, 1): (x1, y0, z1),
            (1, 1, 1): (x1, y1, z1), (0, 1, 1): (x0, y1, z1),
        }
        v = {k: self.add(f"VERTEX_POINT('',#{self._pt(*p)})") for k, p in pts.items()}

        # 12 орієнтованих ребер
        e_b0 = self._line_edge(v[(0, 0, 0)], v[(1, 0, 0)], pts[(0, 0, 0)], pts[(1, 0, 0)])
        e_b1 = self._line_edge(v[(1, 0, 0)], v[(1, 1, 0)], pts[(1, 0, 0)], pts[(1, 1, 0)])
        e_b2 = self._line_edge(v[(1, 1, 0)], v[(0, 1, 0)], pts[(1, 1, 0)], pts[(0, 1, 0)])
        e_b3 = self._line_edge(v[(0, 1, 0)], v[(0, 0, 0)], pts[(0, 1, 0)], pts[(0, 0, 0)])

        e_t0 = self._line_edge(v[(0, 0, 1)], v[(1, 0, 1)], pts[(0, 0, 1)], pts[(1, 0, 1)])
        e_t1 = self._line_edge(v[(1, 0, 1)], v[(1, 1, 1)], pts[(1, 0, 1)], pts[(1, 1, 1)])
        e_t2 = self._line_edge(v[(1, 1, 1)], v[(0, 1, 1)], pts[(1, 1, 1)], pts[(0, 1, 1)])
        e_t3 = self._line_edge(v[(0, 1, 1)], v[(0, 0, 1)], pts[(0, 1, 1)], pts[(0, 0, 1)])

        e_v00 = self._line_edge(v[(0, 0, 0)], v[(0, 0, 1)], pts[(0, 0, 0)], pts[(0, 0, 1)])
        e_v10 = self._line_edge(v[(1, 0, 0)], v[(1, 0, 1)], pts[(1, 0, 0)], pts[(1, 0, 1)])
        e_v11 = self._line_edge(v[(1, 1, 0)], v[(1, 1, 1)], pts[(1, 1, 0)], pts[(1, 1, 1)])
        e_v01 = self._line_edge(v[(0, 1, 0)], v[(0, 1, 1)], pts[(0, 1, 0)], pts[(0, 1, 1)])

        faces = [
            # низ (normal -Z): (0,0,0)->(0,1,0)->(1,1,0)->(1,0,0) CCW з боку -Z
            self._plane_face([(e_b3, False), (e_b2, False), (e_b1, False), (e_b0, False)], (x0, y0, z0), (0, 0, -1), (1, 0, 0), psa),
            # верх (normal +Z): (0,0,1)->(1,0,1)->(1,1,1)->(0,1,1) CCW з боку +Z
            self._plane_face([(e_t0, True), (e_t1, True), (e_t2, True), (e_t3, True)], (x0, y0, z1), (0, 0, 1), (1, 0, 0), psa),
            # y0 (normal -Y): (0,0,0)->(1,0,0)->(1,0,1)->(0,0,1) CCW з боку -Y
            self._plane_face([(e_b0, True), (e_v10, True), (e_t0, False), (e_v00, False)], (x0, y0, z0), (0, -1, 0), (1, 0, 0), psa),
            # y1 (normal +Y): (1,1,0)->(0,1,0)->(0,1,1)->(1,1,1) CCW з боку +Y
            self._plane_face([(e_b2, True), (e_v01, True), (e_t2, False), (e_v11, False)], (x1, y1, z0), (0, 1, 0), (-1, 0, 0), psa),
            # x0 (normal -X): (0,1,0)->(0,0,0)->(0,0,1)->(0,1,1) CCW з боку -X
            self._plane_face([(e_b3, True), (e_v00, True), (e_t3, False), (e_v01, False)], (x0, y0, z0), (-1, 0, 0), (0, 1, 0), psa),
            # x1 (normal +X): (1,0,0)->(1,1,0)->(1,1,1)->(1,0,1) CCW з боку +X
            self._plane_face([(e_b1, True), (e_v11, True), (e_t1, False), (e_v10, False)], (x1, y0, z0), (1, 0, 0), (0, 1, 0), psa),
        ]
        cs = self.add(f"CLOSED_SHELL('',({','.join(f'#{f}' for f in faces)}))")
        self.solids.append(self.add(f"MANIFOLD_SOLID_BREP('',#{cs})"))

    def add_cylinder_fp(self, cx, cy_fp, r, z0, z1, rgb):
        """Вертикальний циліндр уздовж осі Z у координатах футпринта."""
        cy = -cy_fp
        psa = self._color_style(rgb)
        p_b0 = (cx + r, cy, z0)
        p_b1 = (cx - r, cy, z0)
        p_t0 = (cx + r, cy, z1)
        p_t1 = (cx - r, cy, z1)

        vb0 = self.add(f"VERTEX_POINT('',#{self._pt(*p_b0)})")
        vb1 = self.add(f"VERTEX_POINT('',#{self._pt(*p_b1)})")
        vt0 = self.add(f"VERTEX_POINT('',#{self._pt(*p_t0)})")
        vt1 = self.add(f"VERTEX_POINT('',#{self._pt(*p_t1)})")

        # Кола з напрямом +Z (проти годинникової стрілки: +X -> +Y -> -X -> -Y -> +X)
        ax_b = self.add(f"AXIS2_PLACEMENT_3D('',#{self._pt(cx, cy, z0)},#{self._dir(0, 0, 1)},#{self._dir(1, 0, 0)})")
        circ_b = self.add(f"CIRCLE('',#{ax_b},{r:.4f})")
        eb_top = self.add(f"EDGE_CURVE('',#{vb0},#{vb1},#{circ_b},.T.)")     # +X -> -X через +Y
        eb_bot = self.add(f"EDGE_CURVE('',#{vb1},#{vb0},#{circ_b},.T.)")     # -X -> +X через -Y

        ax_t = self.add(f"AXIS2_PLACEMENT_3D('',#{self._pt(cx, cy, z1)},#{self._dir(0, 0, 1)},#{self._dir(1, 0, 0)})")
        circ_t = self.add(f"CIRCLE('',#{ax_t},{r:.4f})")
        et_top = self.add(f"EDGE_CURVE('',#{vt0},#{vt1},#{circ_t},.T.)")
        et_bot = self.add(f"EDGE_CURVE('',#{vt1},#{vt0},#{circ_t},.T.)")

        ev0 = self._line_edge(vb0, vt0, p_b0, p_t0)
        ev1 = self._line_edge(vb1, vt1, p_b1, p_t1)

        # Нижня площина (normal -Z, CCW з боку -Z -> навпаки від +Z)
        f_bot = self._plane_face([(eb_bot, False), (eb_top, False)], (cx, cy, z0), (0, 0, -1), (1, 0, 0), psa)
        # Верхня площина (normal +Z)
        f_top = self._plane_face([(et_top, True), (et_bot, True)], (cx, cy, z1), (0, 0, 1), (1, 0, 0), psa)

        # Циліндрична поверхня, розрізана на 2 половини
        ax_cyl = self.add(f"AXIS2_PLACEMENT_3D('',#{self._pt(cx, cy, z0)},#{self._dir(0, 0, 1)},#{self._dir(1, 0, 0)})")
        cyl_surf = self.add(f"CYLINDRICAL_SURFACE('',#{ax_cyl},{r:.4f})")

        def cyl_half(e_b, e_t, e_start, e_end):
            oes = [
                self.add(f"ORIENTED_EDGE('',*,*,#{e_b},.T.)"),
                self.add(f"ORIENTED_EDGE('',*,*,#{e_end},.T.)"),
                self.add(f"ORIENTED_EDGE('',*,*,#{e_t},.F.)"),
                self.add(f"ORIENTED_EDGE('',*,*,#{e_start},.F.)"),
            ]
            el = self.add(f"EDGE_LOOP('',({','.join(f'#{o}' for o in oes)}))")
            fb = self.add(f"FACE_BOUND('',#{el},.T.)")
            af = self.add(f"ADVANCED_FACE('',(#{fb}),#{cyl_surf},.T.)")
            si = self.add(f"STYLED_ITEM('color',(#{psa}),#{af})")
            self.styles.append(si)
            return af

        f_c1 = cyl_half(eb_top, et_top, ev0, ev1)
        f_c2 = cyl_half(eb_bot, et_bot, ev1, ev0)

        cs = self.add(f"CLOSED_SHELL('',(#{f_bot},#{f_top},#{f_c1},#{f_c2}))")
        self.solids.append(self.add(f"MANIFOLD_SOLID_BREP('',#{cs})"))

    def write(self, path):
        solid_refs = ",".join(f"#{s}" for s in self.solids)
        self.lines[self.shape_rep_id - 1] = (
            f"#{self.shape_rep_id} = ADVANCED_BREP_SHAPE_REPRESENTATION('',(#{self.root_ax},{solid_refs}),#{self.geom_ctx});"
        )
        style_refs = ",".join(f"#{s}" for s in self.styles)
        self.add(f"MECHANICAL_DESIGN_GEOMETRIC_PRESENTATION_REPRESENTATION('',({style_refs}),#{self.geom_ctx})")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("ISO-10303-21;\nHEADER;\n")
            f.write(f"FILE_DESCRIPTION(('model of {self.name}'),'2;1');\n")
            f.write(f"FILE_NAME('{self.name}.step','2026-12-16T00:00:00',('TechBIT'),('TechBIT'),'','gen_main_module_v2_3d.py','');\n")
            f.write("FILE_SCHEMA(('AUTOMOTIVE_DESIGN { 1 0 10303 214 1 1 1 1 }'));\nENDSEC;\nDATA;\n")
            for ln in self.lines:
                f.write(ln + "\n")
            f.write("ENDSEC;\nEND-ISO-10303-21;\n")


# типові кольори KiCad STEP
COL_PCB_DARK = (0.08, 0.25, 0.14)
COL_SHIELD = (0.76, 0.77, 0.79)
COL_STAINLESS = (0.68, 0.70, 0.73)
COL_BLACK = (0.12, 0.12, 0.13)
COL_IVORY = (0.88, 0.85, 0.76)
COL_GOLD = (0.85, 0.70, 0.25)
COL_BRASS = (0.78, 0.62, 0.22)


def make_esp32_s3_wroom_1u():
    """ESP32-S3-WROOM-1U: 18 x 19.2 x 3.2 мм, роз'єм u.FL у (6.0, -7.14) у локальних координатах футпринта."""
    sb = StepBuilder("ESP32-S3-WROOM-1U")
    # підкладка модуля
    sb.add_box_fp(-9.0, 9.0, -9.6, 9.6, 0.0, 0.8, COL_PCB_DARK)
    # металевий екран (відкрита зона антени вгорі, де Y_fp < -4.5)
    sb.add_box_fp(-7.9, 7.9, -4.5, 9.5, 0.8, 3.2, COL_SHIELD)
    # роз'єм u.FL (2.6 x 2.6 основа + коаксіальний циліндр)
    ux, uy = 6.0, -7.14
    sb.add_box_fp(ux - 1.3, ux + 1.3, uy - 1.3, uy + 1.3, 0.8, 1.3, COL_IVORY)
    sb.add_cylinder_fp(ux, uy, 1.0, 1.3, 2.05, COL_GOLD)
    sb.add_cylinder_fp(ux, uy, 0.25, 2.05, 2.15, COL_BRASS)
    # золотисті бокові контакти (для виразності у рендері)
    for k in range(14):
        y = -6.95 + 1.27 * k
        sb.add_box_fp(-9.02, -8.55, y - 0.35, y + 0.35, 0.0, 0.83, COL_GOLD)
        sb.add_box_fp(8.55, 9.02, y - 0.35, y + 0.35, 0.0, 0.83, COL_GOLD)
    for k in range(12):
        x = -6.985 + 1.27 * k
        sb.add_box_fp(x - 0.35, x + 0.35, 9.15, 9.62, 0.0, 0.83, COL_GOLD)
    sb.write(os.path.join(OUT, "ESP32-S3-WROOM-1U.step"))


def make_usbc():
    """G-Switch GT-USB-7051A: вертикальний, отвором угору. Переріз - за шаром F.Fab посадкового місця, висота 10,5 мм."""
    sb = StepBuilder("USB_C_Receptacle_G-Switch_GT-USB-7051A")
    h, r, x = 10.5, 1.58, 2.89                  # висота, півширина і центри заокруглень кожуха 8,94 x 3,16 мм
    # пластикова основа
    sb.add_box_fp(-4.15, 4.15, -1.90, 1.90, 0.0, 1.0, COL_BLACK)
    # металевий кожух із заокругленими боками
    sb.add_box_fp(-x, x, -r, r, 1.0, h, COL_SHIELD)
    for sx in (-x, x):
        sb.add_cylinder_fp(sx, 0.0, r, 1.0, h, COL_SHIELD)
    # темний отвір згори і язичок
    sb.add_box_fp(-x, x, -1.28, 1.28, h, h + 0.02, COL_BLACK)
    for sx in (-x, x):
        sb.add_cylinder_fp(sx, 0.0, 1.28, h, h + 0.02, COL_BLACK)
    sb.add_box_fp(-3.35, 3.35, -0.35, 0.35, h, h + 0.04, COL_IVORY)
    # два ряди контактів
    for k in range(8):
        for sy in (-1, 1):
            px = -2.78 + k * 0.79
            sb.add_box_fp(px - 0.1, px + 0.1, sy * 0.35, sy * 1.2, 0.0, 0.2, COL_GOLD)
    # 4 прохідні ніжки екрана
    for sx in (-2.4, 2.4):
        for sy in (-2.15, 2.15):
            sb.add_box_fp(sx - 0.25, sx + 0.25, sy - 0.15, sy + 0.15, -1.4, 1.0, COL_SHIELD)
            sb.add_box_fp(sx - 0.25, sx + 0.25, sy - 0.15, sy / 2.15 * 1.5, 0.8, 1.2, COL_SHIELD)
    sb.write(os.path.join(OUT, "USB_C_Receptacle_G-Switch_GT-USB-7051A.step"))


def make_microsd():
    """Molex 47219-2001: 13.60 x 14.50 x 1.85 мм, відкидна кришка."""
    sb = StepBuilder("microSD_HC_Molex_47219-2001")
    # пластикова основа
    sb.add_box_fp(-6.80, 6.80, -7.25, 7.25, 0.0, 0.85, COL_BLACK)
    # металева відкидна кришка
    sb.add_box_fp(-6.65, 6.65, -7.05, 7.05, 0.85, 1.85, COL_STAINLESS)
    # 4 лапки кріплення екрана
    for sx in (-6.875, 6.875):
        for sy in (-4.70, 3.60):
            sb.add_box_fp(sx - 0.55, sx + 0.55, sy - 0.85, sy + 0.85, 0.0, 0.45, COL_SHIELD)
    # 8 позолочених контактів
    for k in range(8):
        x = -3.205 + k * 1.10
        sb.add_box_fp(x - 0.28, x + 0.28, -2.75, -1.45, 0.0, 0.35, COL_GOLD)
    sb.write(os.path.join(OUT, "microSD_HC_Molex_47219-2001.step"))


def make_ts1187a():
    """XKB TS-1187A-B-A-B: 5.10 x 5.10 x 1.50 мм."""
    sb = StepBuilder("SW_Push_1P1T_XKB_TS-1187A")
    sb.add_box_fp(-2.55, 2.55, -2.55, 2.55, 0.0, 0.75, COL_IVORY)
    sb.add_box_fp(-2.45, 2.45, -2.45, 2.45, 0.75, 1.05, COL_SHIELD)
    sb.add_cylinder_fp(0.0, 0.0, 1.0, 1.05, 1.50, COL_BRASS)
    for sx in (-2.80, 2.80):
        for sy in (-1.88, 1.88):
            sb.add_box_fp(sx - 0.45, sx + 0.45, sy - 0.30, sy + 0.30, 0.0, 0.35, COL_SHIELD)
    sb.write(os.path.join(OUT, "SW_Push_1P1T_XKB_TS-1187A.step"))


def make_nano2():
    """Littelfuse NANO2 серії 452: 6,10 x 2,69 x 2,69 мм, керамічний корпус і два ковпачки."""
    sb = StepBuilder("Fuse_Littelfuse-NANO2-452")
    sb.add_box_fp(-1.85, 1.85, -1.25, 1.25, 0.10, 2.60, COL_IVORY)
    for x0, x1 in ((-3.05, -1.85), (1.85, 3.05)):
        sb.add_box_fp(x0, x1, -1.345, 1.345, 0.0, 2.69, COL_SHIELD)
    sb.write(os.path.join(OUT, "Fuse_Littelfuse-NANO2-452.step"))


def main():
    os.makedirs(OUT, exist_ok=True)
    make_esp32_s3_wroom_1u()
    make_usbc()
    make_microsd()
    make_ts1187a()
    make_nano2()
    print("generated 5 STEP models in", OUT)


if __name__ == "__main__":
    main()
