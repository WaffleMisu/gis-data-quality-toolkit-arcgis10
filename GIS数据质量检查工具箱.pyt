# -*- coding: gbk -*-
"""Python toolbox entry point for the ArcGIS Desktop 10.2 GIS check tools."""

import imp
import os
import sys
import traceback

import arcpy


SOURCE_TYPES = ["GPFeatureLayer", "DEFeatureClass", "DEWorkspace", "DEFeatureDataset"]


def make_parameter(display_name, name, datatype, required=True, direction="Input"):
    return arcpy.Parameter(
        displayName=display_name,
        name=name,
        datatype=datatype,
        parameterType="Required" if required else "Optional",
        direction=direction)


def source_parameter():
    return make_parameter(u"输入数据", "source", SOURCE_TYPES)


def output_workspace_parameter():
    return make_parameter(u"输出文件夹或结果 GDB", "output_location", "DEWorkspace")


def text_file_parameter(display_name, name):
    parameter = make_parameter(display_name, name, "DEFile")
    parameter.filter.list = ["txt"]
    return parameter


def value_list_parameter(display_name, name, values, default_value):
    parameter = make_parameter(display_name, name, "GPString")
    parameter.filter.type = "ValueList"
    parameter.filter.list = values
    parameter.value = default_value
    return parameter


def _script_path(file_name):
    base = os.path.dirname(os.path.abspath(__file__))
    if not isinstance(base, unicode):
        base = base.decode(sys.getfilesystemencoding() or "mbcs")
    return os.path.join(base, file_name)


def exception_text(exception):
    if isinstance(exception, unicode):
        return exception
    if isinstance(exception, str):
        for encoding in ("gbk", "utf-8", "mbcs"):
            try:
                return exception.decode(encoding)
            except Exception:
                pass
        return exception.decode("gbk", "replace")
    return unicode(exception)


def run_script(file_name, parameters, messages):
    path = _script_path(file_name)
    if not os.path.isfile(path):
        raise ValueError(u"找不到脚本文件：%s" % path)
    module_name = "gis_quality_tool_%s_%s" % (file_name[:2], os.getpid())
    module = imp.load_source(
        module_name, path.encode(sys.getfilesystemencoding() or "mbcs"))
    values = [parameter.valueAsText or u"" for parameter in parameters]
    original = arcpy.GetParameterAsText
    arcpy.GetParameterAsText = lambda index: values[index] if index < len(values) else u""
    try:
        module.main()
    except arcpy.ExecuteError:
        messages.addErrorMessage(arcpy.GetMessages(2))
        raise
    except ValueError as exc:
        messages.addErrorMessage(exception_text(exc))
        raise arcpy.ExecuteError
    except Exception:
        messages.addErrorMessage(traceback.format_exc())
        raise
    finally:
        arcpy.GetParameterAsText = original


class Toolbox(object):
    def __init__(self):
        self.label = u"GIS 数据质量检查工具箱"
        self.alias = "gis_quality_check"
        self.tools = [
            DatabaseInventory, FieldSchemaCheck, ValidValueCheck, UniqueIdCheck,
            GeometryQualityCheck, AreaFieldCheck, OverlapGapCheck,
            ChangeComparison, ABRatio, CategoryFlow
        ]


class ToolBase(object):
    canRunInBackground = False

    def isLicensed(self):
        return True

    def updateParameters(self, parameters):
        return

    def updateMessages(self, parameters):
        return

    def execute(self, parameters, messages):
        run_script(self.script_file, parameters, messages)


class DatabaseInventory(ToolBase):
    label = u"01 数据库清查"
    description = u"清查要素类、要素数据集、字段数、要素数、坐标系和空几何。"
    script_file = u"01_数据库清查.py"

    def getParameterInfo(self):
        scan_null = make_parameter(u"是否扫描空几何", "scan_null_geometry", "GPBoolean", False)
        scan_null.value = False
        return [source_parameter(), output_workspace_parameter(), scan_null]


class FieldSchemaCheck(ToolBase):
    label = u"02 字段结构检查"
    description = u"按配置检查字段名、别名、类型、长度、必填空值和多余字段。"
    script_file = u"02_字段结构检查.py"

    def getParameterInfo(self):
        check_extra = make_parameter(u"检查多余字段", "check_extra", "GPBoolean", False)
        check_extra.value = True
        return [source_parameter(), text_file_parameter(u"字段结构配置文件", "config_path"),
                check_extra, output_workspace_parameter()]


class ValidValueCheck(ToolBase):
    label = u"03 字段合法值检查"
    description = u"按配置检查字段非法值和不允许的空值。"
    script_file = u"03_字段合法值检查.py"

    def getParameterInfo(self):
        return [source_parameter(), text_file_parameter(u"合法值配置文件", "config_path"),
                output_workspace_parameter()]


class UniqueIdCheck(ToolBase):
    label = u"04 唯一编号检查"
    description = u"检查一个字段或多个字段组合是否为空和重复。"
    script_file = u"04_唯一编号检查.py"

    def getParameterInfo(self):
        fields = make_parameter(u"编号字段（多个用英文逗号分隔）", "id_fields", "GPString")
        allow_empty = make_parameter(u"是否允许空编号", "allow_empty", "GPBoolean", False)
        allow_empty.value = False
        return [source_parameter(), fields, allow_empty, output_workspace_parameter()]


class GeometryQualityCheck(ToolBase):
    label = u"05 几何质量检查"
    description = u"检查官方几何错误、定位错误位置，并检查可调阈值的尖锐角。"
    script_file = u"05_几何质量检查.py"

    def getParameterInfo(self):
        angle = make_parameter(u"尖锐角阈值（度，0 表示关闭）", "sharp_angle", "GPDouble", False)
        angle.value = 15.0
        return [source_parameter(), output_workspace_parameter(), angle]


class AreaFieldCheck(ToolBase):
    label = u"06 面积字段检查"
    description = u"对比面积字段与 SHAPE@AREA，并按容差输出问题要素。"
    script_file = u"06_面积字段检查.py"

    def getParameterInfo(self):
        area_field = make_parameter(u"面积字段", "area_field", "GPString")
        area_unit = value_list_parameter(
            u"面积字段单位", "area_unit", [u"平方米", u"公顷", u"亩"], u"平方米")
        tolerance = make_parameter(u"容差（平方米）", "tolerance_m2", "GPDouble", False)
        tolerance.value = 0.01
        return [source_parameter(), area_field, area_unit, tolerance,
                output_workspace_parameter()]


class OverlapGapCheck(ToolBase):
    label = u"07 重叠与缝隙检查"
    description = u"检查面要素间重叠和范围内缝隙或内部封闭孔洞。"
    script_file = u"07_重叠与缝隙检查.py"

    def getParameterInfo(self):
        source = make_parameter(u"输入面图层", "source", "GPFeatureLayer")
        boundary = make_parameter(u"范围面（可留空）", "boundary", "GPFeatureLayer", False)
        minimum_area = make_parameter(u"最小报告面积（平方米）", "minimum_area", "GPDouble", False)
        minimum_area.value = 0.01
        return [source, boundary, minimum_area, output_workspace_parameter()]


class ChangeComparison(ToolBase):
    label = u"08 版本前后对比与占比"
    description = u"对比变更前后要素，仅输出新增、灭失、属性变化、拆分合并四个图层，并保留来源图层全部属性字段。"
    script_file = u"08_版本前后对比与占比.py"

    def __init__(self):
        super(ChangeComparison, self).__init__()
        self._field_sources = None

    def getParameterInfo(self):
        old_features = make_parameter(u"变更前图层 A", "old_features", "GPFeatureLayer")
        new_features = make_parameter(u"变更后图层 B", "new_features", "GPFeatureLayer")
        old_id = make_parameter(u"变更前标识字段", "old_id", "Field", False)
        old_id.parameterDependencies = [old_features.name]
        new_id = make_parameter(u"变更后标识字段", "new_id", "Field", False)
        new_id.parameterDependencies = [new_features.name]
        compare_fields = arcpy.Parameter(
            displayName=u"比较字段（勾选需要检查属性变化的字段，留空比较全部同名字段）",
            name="compare_fields",
            datatype="GPString",
            parameterType="Optional",
            direction="Input")
        compare_fields.multiValue = True
        compare_fields.filter.type = "ValueList"
        threshold = make_parameter(
            u"图形未变化判定阈值（双向重合百分比）",
            "geometry_threshold", "GPDouble", False)
        threshold.value = 99.99
        min_overlap = make_parameter(u"最小有效相交面积（平方米）", "min_overlap_area", "GPDouble", False)
        min_overlap.value = 1.0
        return [old_features, new_features, old_id, new_id, compare_fields,
                threshold, min_overlap, output_workspace_parameter()]

    def updateParameters(self, parameters):
        if len(parameters) < 5:
            return
        old_text = parameters[0].valueAsText or u""
        new_text = parameters[1].valueAsText or u""
        sources = (old_text, new_text)
        if sources == self._field_sources:
            return

        selected_text = parameters[4].valueAsText or u""
        self._field_sources = sources
        if not old_text or not new_text:
            parameters[4].filter.list = []
            if selected_text:
                parameters[4].value = None
            return

        try:
            excluded = ("OID", "GEOMETRY", "GLOBALID")
            old_fields = [field for field in arcpy.ListFields(old_text)
                          if field.type.upper() not in excluded]
            new_keys = set(field.name.upper() for field in arcpy.ListFields(new_text)
                           if field.type.upper() not in excluded)
            names = [field.name for field in old_fields
                     if field.name.upper() in new_keys]
            parameters[4].filter.list = names

            if selected_text:
                name_map = dict((name.upper(), name) for name in names)
                selected = []
                for item in selected_text.split(u";"):
                    key = item.strip().strip(u"'").strip(u'"').upper()
                    if key in name_map and name_map[key] not in selected:
                        selected.append(name_map[key])
                parameters[4].value = u";".join(selected) if selected else None
        except Exception:
            parameters[4].filter.list = []
            if selected_text:
                parameters[4].value = None
        return

class ABRatio(ToolBase):
    label = u"09 A、B 图层占比"
    description = u"保留每条 B 落入 A 的比例，并按每条 A 计算融合后 B 的覆盖面积和比例。"
    script_file = u"09_AB图层占比.py"

    def getParameterInfo(self):
        features_a = make_parameter(u"A 图层（面）", "features_a", "GPFeatureLayer")
        features_b = make_parameter(u"B 图层（面）", "features_b", "GPFeatureLayer")
        output = make_parameter(u"输出 B 结果要素类", "output_features", "DEFeatureClass",
                                True, "Output")
        output_a = make_parameter(u"输出 A 母层结果要素类", "output_a_features", "DEFeatureClass",
                                  True, "Output")
        return [features_a, features_b, output, output_a]


class CategoryFlow(ToolBase):
    label = u"10 分类流量变化统计"
    description = u"统计各图层和全库的分类流向条数、面积、占比及大流量提醒。"
    script_file = u"10_分类流量变化统计.py"

    def getParameterInfo(self):
        before_field = make_parameter(u"变更前分类字段", "before_field", "GPString")
        after_field = make_parameter(u"变更后分类字段", "after_field", "GPString")
        area_field = make_parameter(u"面积字段（留空使用 SHAPE@AREA）", "area_field", "GPString", False)
        area_unit = value_list_parameter(
            u"面积字段单位", "area_unit", [u"平方米", u"公顷", u"亩"], u"平方米")
        unchanged = make_parameter(u"是否包含前后相同记录", "include_unchanged", "GPBoolean", False)
        unchanged.value = False
        minimum_count = make_parameter(u"大流量提醒最小条数", "minimum_count", "GPLong", False)
        minimum_count.value = 0
        minimum_mu = make_parameter(u"大流量提醒最小面积（亩）", "minimum_mu", "GPDouble", False)
        minimum_mu.value = 0.0
        return [source_parameter(), before_field, after_field, area_field, area_unit,
                unchanged, minimum_count, minimum_mu, output_workspace_parameter()]
