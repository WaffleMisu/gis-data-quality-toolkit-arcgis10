# -*- coding: gbk -*-
import os

import arcpy
import gis_check_common as common


def parse_minimum_area(value):
    text = common.clean_text(value)
    if not text:
        return 0.0
    try:
        minimum_area = float(text)
    except Exception:
        raise ValueError(u"最小报告面积必须是大于或等于 0 的数字")
    if minimum_area < 0.0:
        raise ValueError(u"最小报告面积不能小于 0")
    return minimum_area


def make_oid_copy(source, gdb, name, oid_field_output):
    desc = arcpy.Describe(source)
    path = common.create_polygon_fc(
        gdb, name, desc.spatialReference, [(oid_field_output, "LONG")])
    search = arcpy.da.SearchCursor(source, ["OID@", "SHAPE@"])
    insert = arcpy.da.InsertCursor(path, [oid_field_output, "SHAPE@"])
    try:
        for oid_value, geometry in search:
            if not common.geometry_is_empty(geometry):
                insert.insertRow((int(oid_value), geometry))
    finally:
        del search
        del insert
    return path


def fid_fields(union_output):
    return [field.name for field in arcpy.ListFields(union_output)
            if common.clean_text(field.name).upper().startswith(u"FID_")]


def main():
    source = arcpy.GetParameterAsText(0)
    boundary = common.clean_text(arcpy.GetParameterAsText(1))
    minimum_area = parse_minimum_area(arcpy.GetParameterAsText(2))
    output_location = arcpy.GetParameterAsText(3)
    common.require_polygon(source)
    common.warn_if_area_not_metres(source)
    if boundary:
        common.require_polygon(boundary)
    gdb = common.ensure_result_gdb(output_location, source)
    sr = arcpy.Describe(source).spatialReference
    temporary = []

    overlap_output = common.create_polygon_fc(
        gdb, u"07_OVERLAPS_%s" % common.dataset_name(source), sr,
        [("OID_A", "LONG"), ("OID_B", "LONG"), ("AREA_M2", "DOUBLE")])
    gap_output = common.create_polygon_fc(
        gdb, u"07_GAPS_%s" % common.dataset_name(source), sr,
        [("AREA_M2", "DOUBLE")])
    report_rows = []

    try:
        copy_a = make_oid_copy(source, gdb, u"TMP07_A_%s" % common.timestamp(), "OID_A")
        copy_b = make_oid_copy(source, gdb, u"TMP07_B_%s" % common.timestamp(), "OID_B")
        intersection = common.temp_path(gdb, "TMP07_INTERSECT")
        temporary.extend([copy_a, copy_b, intersection])
        arcpy.Intersect_analysis([copy_a, copy_b], intersection, "ALL", "", "INPUT")
        search = arcpy.da.SearchCursor(intersection, ["OID_A", "OID_B", "SHAPE@", "SHAPE@AREA"])
        insert = arcpy.da.InsertCursor(overlap_output, ["OID_A", "OID_B", "AREA_M2", "SHAPE@"])
        try:
            for oid_a, oid_b, geometry, area_m2 in search:
                if oid_a is None or oid_b is None or int(oid_a) >= int(oid_b):
                    continue
                area_m2 = float(area_m2 or 0.0)
                if common.geometry_is_empty(geometry) or area_m2 <= minimum_area:
                    continue
                insert.insertRow((int(oid_a), int(oid_b), area_m2, geometry))
                report_rows.append((common.dataset_name(source), u"OVERLAP", int(oid_a),
                                    int(oid_b), area_m2, u"两要素实际重叠面"))
        finally:
            del search
            del insert

        cover = common.temp_path(gdb, "TMP07_COVER")
        union_output = common.temp_path(gdb, "TMP07_UNION")
        temporary.extend([cover, union_output])
        arcpy.Dissolve_management(source, cover)
        if boundary:
            bound = common.temp_path(gdb, "TMP07_BOUND")
            temporary.append(bound)
            arcpy.Dissolve_management(boundary, bound)
            arcpy.Union_analysis([bound, cover], union_output, "ONLY_FID", "", "NO_GAPS")
            fields = fid_fields(union_output)
            if len(fields) < 2:
                raise ValueError(u"Union 结果未生成两个 FID 字段，无法识别范围内缝隙")
            gap_cursor_fields = [fields[0], fields[1], "SHAPE@", "SHAPE@AREA"]
            def is_gap(row):
                return row[0] is not None and int(row[0]) >= 0 and row[1] is not None and int(row[1]) == -1
        else:
            arcpy.Union_analysis([cover], union_output, "ONLY_FID", "", "NO_GAPS")
            fields = fid_fields(union_output)
            if not fields:
                raise ValueError(u"Union 结果未生成 FID 字段，无法识别封闭孔洞")
            gap_cursor_fields = [fields[0], "SHAPE@", "SHAPE@AREA"]
            def is_gap(row):
                return row[0] is not None and int(row[0]) == -1

        search = arcpy.da.SearchCursor(union_output, gap_cursor_fields)
        insert = arcpy.da.InsertCursor(gap_output, ["AREA_M2", "SHAPE@"])
        gap_number = 0
        try:
            for row in search:
                if not is_gap(row):
                    continue
                geometry = row[-2]
                area_m2 = float(row[-1] or 0.0)
                if common.geometry_is_empty(geometry) or area_m2 <= minimum_area:
                    continue
                gap_number += 1
                insert.insertRow((area_m2, geometry))
                report_rows.append((common.dataset_name(source), u"GAP", None, None, area_m2,
                                    u"范围内缝隙" if boundary else u"图层内部封闭孔洞"))
        finally:
            del search
            del insert
    finally:
        for item in reversed(temporary):
            common.delete_if_exists(item)

    specs = [
        ("LAYER", "TEXT", 128), ("ISSUE", "TEXT", 30), ("OID_A", "LONG"),
        ("OID_B", "LONG"), ("AREA_M2", "DOUBLE"), ("DETAIL", "TEXT", 500)
    ]
    table = common.create_table(gdb, "07_OVERLAP_GAP_CHECK", specs)
    common.insert_rows(table, [item[0] for item in specs], report_rows)
    report = common.report_file(output_location, u"07_重叠与缝隙检查结果.txt")
    common.write_tsv(report,
                     [u"图层", u"问题", u"源OID_A", u"源OID_B", u"面积平方米", u"说明"], report_rows)
    common.final_messages(table, report, [overlap_output, gap_output])


if __name__ == "__main__":
    common.execute_tool(main)
