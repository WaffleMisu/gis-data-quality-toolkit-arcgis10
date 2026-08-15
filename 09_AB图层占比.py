# -*- coding: gbk -*-
import os

import arcpy
import gis_check_common as common


B_FIELD_SPECS = [
    ("B_JOIN_ID", "LONG"), ("B_AREA_M2", "DOUBLE"),
    ("IN_A_M2", "DOUBLE"), ("IN_A_PCT", "DOUBLE")]
A_FIELD_SPECS = [
    ("A_JOIN_ID", "LONG"), ("A_AREA_M2", "DOUBLE"),
    ("B_COV_M2", "DOUBLE"), ("B_COV_PCT", "DOUBLE")]


def prepare_result_fields(output_features, field_specs):
    existing = common.field_map(output_features)
    for field_name, field_type in field_specs:
        if field_name in existing:
            arcpy.DeleteField_management(output_features, existing[field_name].name)
    for field_name, field_type in field_specs:
        common.add_field(output_features, field_name, field_type)


def normalized_catalog_path(dataset):
    text = common.clean_text(dataset)
    try:
        text = common.clean_text(arcpy.Describe(dataset).catalogPath) or text
    except Exception:
        pass
    return os.path.normcase(os.path.abspath(text))


def validate_paths(features_a, features_b, output_b_features, output_a_features):
    if not common.clean_text(output_b_features) or not common.clean_text(output_a_features):
        raise ValueError(u"必须同时指定 B 结果和 A 母层结果的输出路径")
    input_paths = set([
        normalized_catalog_path(features_a), normalized_catalog_path(features_b)])
    output_paths = [
        normalized_catalog_path(output_b_features), normalized_catalog_path(output_a_features)]
    if output_paths[0] == output_paths[1]:
        raise ValueError(u"B 结果和 A 结果必须使用不同的输出要素类路径")
    if any(path in input_paths for path in output_paths):
        raise ValueError(u"输出路径不能覆盖 A 或 B 输入图层")


def initialize_result(output_features, join_field, area_field, coverage_field, percent_field):
    cursor = arcpy.da.UpdateCursor(
        output_features,
        ["OID@", "SHAPE@AREA", join_field, area_field, coverage_field, percent_field])
    try:
        for row in cursor:
            row[2] = int(row[0])
            row[3] = float(row[1] or 0.0)
            row[4] = 0.0
            row[5] = 0.0
            cursor.updateRow(row)
    finally:
        del cursor


def read_covered_areas(intersection, join_field):
    covered = {}
    cursor = arcpy.da.SearchCursor(intersection, [join_field, "SHAPE@AREA"])
    try:
        for join_id, area_value in cursor:
            if join_id is None:
                continue
            key = int(join_id)
            covered[key] = covered.get(key, 0.0) + float(area_value or 0.0)
    finally:
        del cursor
    return covered


def update_coverage(output_features, join_field, area_field, coverage_field,
                    percent_field, covered):
    cursor = arcpy.da.UpdateCursor(
        output_features, [join_field, area_field, coverage_field, percent_field])
    try:
        for row in cursor:
            join_id = int(row[0])
            total_area = max(float(row[1] or 0.0), 0.0)
            covered_area = max(covered.get(join_id, 0.0), 0.0)
            if total_area > 0.0:
                covered_area = min(covered_area, total_area)
                row[2] = covered_area
                row[3] = min(max(common.percent(covered_area, total_area), 0.0), 100.0)
            else:
                row[2] = 0.0
                row[3] = 0.0
            cursor.updateRow(row)
    finally:
        del cursor


def main():
    features_a = arcpy.GetParameterAsText(0)
    features_b = arcpy.GetParameterAsText(1)
    output_b_features = arcpy.GetParameterAsText(2)
    output_a_features = arcpy.GetParameterAsText(3)
    validate_paths(features_a, features_b, output_b_features, output_a_features)
    common.require_polygon(features_a)
    common.require_polygon(features_b)
    common.warn_if_area_not_metres(features_a)
    common.warn_if_area_not_metres(features_b)
    common.delete_if_exists(output_b_features)
    common.delete_if_exists(output_a_features)
    arcpy.CopyFeatures_management(features_b, output_b_features)
    arcpy.CopyFeatures_management(features_a, output_a_features)
    prepare_result_fields(output_b_features, B_FIELD_SPECS)
    prepare_result_fields(output_a_features, A_FIELD_SPECS)
    initialize_result(output_b_features, "B_JOIN_ID", "B_AREA_M2", "IN_A_M2", "IN_A_PCT")
    initialize_result(output_a_features, "A_JOIN_ID", "A_AREA_M2", "B_COV_M2", "B_COV_PCT")

    # Keep temporary feature classes in a verified file GDB. A stale ArcGIS
    # scratch setting can otherwise generate invalid names such as .shp.shp.
    scratch = common._file_gdb_path(output_b_features)
    if not scratch:
        scratch = common._file_gdb_path(output_a_features)
    if not scratch or not arcpy.Exists(scratch):
        scratch = common.ensure_result_gdb(
            os.path.dirname(output_b_features), features_a, features_b)
    dissolved_a = common.temp_path(scratch, "TMP09_A_DISSOLVE")
    dissolved_b = common.temp_path(scratch, "TMP09_B_DISSOLVE")
    intersection_b = common.temp_path(scratch, "TMP09_B_INTERSECT")
    intersection_a = common.temp_path(scratch, "TMP09_A_INTERSECT")
    try:
        if int(arcpy.GetCount_management(features_a).getOutput(0)) > 0:
            # B 结果：保留原逻辑，先融合 A，再按每条 B 计算 B 落入 A 的比例。
            arcpy.Dissolve_management(features_a, dissolved_a)
            arcpy.Intersect_analysis(
                [output_b_features, dissolved_a], intersection_b, "ALL", "", "INPUT")
            covered_b = read_covered_areas(intersection_b, "B_JOIN_ID")
            update_coverage(
                output_b_features, "B_JOIN_ID", "B_AREA_M2",
                "IN_A_M2", "IN_A_PCT", covered_b)

        if int(arcpy.GetCount_management(features_b).getOutput(0)) > 0:
            # A 结果：先融合整个 B，避免碎片或 B 内部重叠造成重复计面积。
            arcpy.Dissolve_management(features_b, dissolved_b)
            arcpy.Intersect_analysis(
                [output_a_features, dissolved_b], intersection_a, "ALL", "", "INPUT")
            covered_a = read_covered_areas(intersection_a, "A_JOIN_ID")
            update_coverage(
                output_a_features, "A_JOIN_ID", "A_AREA_M2",
                "B_COV_M2", "B_COV_PCT", covered_a)
    finally:
        common.delete_if_exists(intersection_a)
        common.delete_if_exists(intersection_b)
        common.delete_if_exists(dissolved_b)
        common.delete_if_exists(dissolved_a)

    common.message(u"已完成：B 结果保留每条 B 的落入 A 比例；A 结果保留全部 A 要素并写入 B 覆盖比例。")
    common.message(u"B 输出要素类：%s" % output_b_features)
    common.message(u"A 输出要素类：%s" % output_a_features)


if __name__ == "__main__":
    common.execute_tool(main)
