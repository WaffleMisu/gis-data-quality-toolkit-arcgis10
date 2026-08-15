# -*- coding: gbk -*-
import arcpy
import gis_check_common as common


def parse_tolerance(value):
    text = common.clean_text(value)
    if not text:
        return 0.01
    try:
        tolerance = float(text)
    except Exception:
        raise ValueError(u"面积容差必须是大于或等于 0 的数字")
    if tolerance < 0.0:
        raise ValueError(u"面积容差不能小于 0")
    return tolerance


def main():
    source = arcpy.GetParameterAsText(0)
    area_field = common.clean_text(arcpy.GetParameterAsText(1))
    area_unit = arcpy.GetParameterAsText(2) or u"平方米"
    tolerance_m2 = parse_tolerance(arcpy.GetParameterAsText(3))
    output_location = arcpy.GetParameterAsText(4)
    if not area_field:
        raise ValueError(u"面积字段不能为空")
    feature_classes = common.list_feature_classes(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    factor = common.area_factor_to_m2(area_unit)
    result_rows = []
    copied_paths = []

    for feature_class in feature_classes:
        layer_name = common.dataset_name(feature_class)
        try:
            common.require_polygon(feature_class)
        except Exception:
            continue
        common.warn_if_area_not_metres(feature_class)
        actual_field = common.find_field(feature_class, area_field)
        if actual_field is None:
            result_rows.append((layer_name, None, u"MISSING_FIELD", None, None, None, None, None,
                                u"面积字段不存在"))
            continue
        problem_oids = set()
        cursor = arcpy.da.SearchCursor(feature_class, ["OID@", actual_field.name, "SHAPE@AREA"])
        try:
            for oid_value, stored_value, geometry_area in cursor:
                issue = None
                detail = u""
                stored_m2 = None
                difference = None
                difference_pct = None
                stored_raw = None if stored_value is None else common.clean_text(stored_value)
                if common.value_is_empty(stored_value):
                    issue = u"EMPTY_AREA"
                    detail = u"面积字段为空"
                else:
                    try:
                        stored_m2 = float(stored_value) * factor
                    except Exception:
                        issue = u"NON_NUMERIC_AREA"
                        detail = u"面积字段无法转换为数字"
                if issue is None and stored_m2 < 0:
                    issue = u"NEGATIVE_AREA"
                    detail = u"面积字段为负数"
                if issue is None and geometry_area is None:
                    issue = u"EMPTY_GEOMETRY"
                    detail = u"几何为空"
                if issue is None:
                    difference = stored_m2 - float(geometry_area)
                    difference_pct = common.percent(abs(difference), geometry_area)
                    if abs(difference) > tolerance_m2:
                        issue = u"AREA_DIFFERENCE"
                        detail = u"字段面积与几何面积差值超过容差"
                if issue:
                    source_oid = int(oid_value)
                    problem_oids.add(source_oid)
                    result_rows.append((layer_name, source_oid, issue, stored_raw, stored_m2,
                                        geometry_area, difference, difference_pct, detail))
        finally:
            del cursor
        if problem_oids:
            copied = common.copy_features_by_oids(
                feature_class, problem_oids, gdb, u"06_面积问题_%s" % layer_name)
            if copied:
                copied_paths.append(copied)

    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE_OID", "LONG"), ("ISSUE", "TEXT", 40),
        ("STORED_RAW", "TEXT", 500), ("STORED_M2", "DOUBLE"), ("GEOM_M2", "DOUBLE"),
        ("DIFF_M2", "DOUBLE"), ("DIFF_PCT", "DOUBLE"), ("DETAIL", "TEXT", 500)
    ]
    table = common.create_table(gdb, "06_AREA_FIELD_CHECK", specs)
    common.insert_rows(table, [item[0] for item in specs], result_rows)
    report = common.report_file(output_location, u"06_面积字段检查结果.txt")
    common.write_tsv(report,
                     [u"图层", u"源OID", u"问题", u"字段原值", u"字段平方米", u"几何平方米",
                      u"差值平方米", u"差值比例%", u"说明"], result_rows)
    common.final_messages(table, report, copied_paths)


if __name__ == "__main__":
    common.execute_tool(main)
