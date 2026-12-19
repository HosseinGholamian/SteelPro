# -*- coding: utf-8 -*-
"""
bim/__init__.py
ماژول خروجی سه‌بعدی BIM استاندارد IFC4 (سازگار با Tekla Structures، Autodesk Revit، Navisworks و BIMvision)
"""
from bim.ifc4_exporter import IFC4ExportOptions, IFC4ExportStats, export_model_to_ifc4

__all__ = ["IFC4ExportOptions", "IFC4ExportStats", "export_model_to_ifc4"]
