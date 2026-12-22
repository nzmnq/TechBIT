"""Кольори й вигляд для enclosure/axle_box.FCStd. Їх можна задати лише у вікні FreeCAD, тому gen_axle_enclosure.py --rebuild
запускає цей файл через FreeCAD, а вікно закривається саме."""
import os
import FreeCAD as App
import FreeCADGui as Gui
from PySide import QtCore

PATH = os.environ["AXLE_BOX"]
#        тіло: (колір, прозорість у відсотках)
LOOK = {"Base": ((0.16, 0.36, 0.58), 0), "Lid": ((0.62, 0.70, 0.78), 70), "Scraper": ((0.85, 0.45, 0.15), 0),
        "SilRing": ((0.95, 0.95, 0.92), 0), "SilGlands": ((0.95, 0.95, 0.92), 30), "Glue": ((0.95, 0.66, 0.16), 0),
        "Cables": ((0.12, 0.12, 0.13), 0), "Board": ((0.15, 0.50, 0.28), 0), "Modules": ((0.25, 0.28, 0.48), 0)}


def paint():
    try:
        doc = App.openDocument(PATH)
        # без збереженого вигляду FreeCAD відкриває все прихованим; групи першими, бо вони тягнуть за собою вміст
        tips = {doc.getObject(n).Tip.Name for n in ("Base", "Lid", "Scraper", "SilRing")}
        for n in ("Print", "Reference"):
            doc.getObject(n).ViewObject.Visibility = True
        for o in doc.Objects:
            if o.Name not in ("Print", "Reference"):
                o.ViewObject.Visibility = o.Name in LOOK or o.Name in tips
        for name, (color, alpha) in LOOK.items():
            v = doc.getObject(name).ViewObject
            v.ShapeColor = color
            v.Transparency = alpha
        view = Gui.getDocument(doc.Name).activeView()
        view.viewIsometric()
        view.fitAll()
        tmp = PATH[:-6] + ".tmp.FCStd"
        doc.saveCopy(tmp)                    # копія, а не save(): так FreeCAD не лишає файлів FCBak
        os.replace(tmp, PATH)
        if os.environ.get("AXLE_SHOT"):
            view.saveImage(os.environ["AXLE_SHOT"], 1600, 1100, "White")
            Gui.updateGui()
            Gui.getMainWindow().grab().save(os.environ["AXLE_SHOT"] + ".win.png")
    except Exception as e:
        App.Console.PrintError(f"paint: {e}\n")
    finally:
        os._exit(0)


QtCore.QTimer.singleShot(1500, paint)
