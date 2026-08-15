# -*- coding: gbk -*-
import arcpy
import gis_check_common as common


def main():
    source = arcpy.GetParameterAsText(0)
    output_location = arcpy.GetParameterAsText(1)
    scan_null_geometry = common.parse_bool(arcpy.GetParameterAsText(2), False)
    feature_infos = common.list_feature_class_infos(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    rows = []

    common.message(u"最终发现 %s 个要素类，按根目录、要素数据集、要素类名称排序。" %
                   len(feature_infos))
    for sequence, feature_info in enumerate(feature_infos, 1):
        feature_class = feature_info["path"]
        name = feature_info["name"]
        feature_dataset = feature_info["feature_dataset"]
        common.message(u"正在清查：%s" % name)
        try:
            desc = arcpy.Describe(feature_class)
            sr_name, wkid = common.spatial_reference_text(feature_class)
            feature_count = int(arcpy.GetCount_management(feature_class).getOutput(0))
            null_count = -1
            if scan_null_geometry:
                null_count = 0
                cursor = arcpy.da.SearchCursor(feature_class, ["SHAPE@"])
                try:
                    for item in cursor:
                        geometry = item[0]
                        if common.geometry_is_empty(geometry):
                            null_count += 1
                finally:
                    del cursor
            rows.append((
                sequence, name, common.clean_text(feature_class), feature_dataset,
                common.clean_text(desc.shapeType),
                feature_count, len(arcpy.ListFields(feature_class)), sr_name, wkid,
                u"是" if getattr(desc, "hasZ", False) else u"否",
                u"是" if getattr(desc, "hasM", False) else u"否",
                null_count, u"正常", u""
            ))
        except Exception as exc:
            common.warning(u"%s 清查失败：%s" % (name, common.to_unicode(exc)))
            rows.append((sequence, name, common.clean_text(feature_class), feature_dataset,
                         u"", -1, -1, u"", 0,
                         u"", u"", -1, u"失败", common.to_unicode(exc)))

    specs = [
        ("SEQ_NO", "LONG"), ("LAYER", "TEXT", 128), ("SOURCE", "TEXT", 500),
        ("FEATURE_DS", "TEXT", 128), ("GEOM_TYPE", "TEXT", 30),
        ("FEAT_COUNT", "LONG"), ("FIELD_COUNT", "LONG"), ("SR_NAME", "TEXT", 255),
        ("WKID", "LONG"), ("HAS_Z", "TEXT", 4), ("HAS_M", "TEXT", 4),
        ("NULL_GEOM", "LONG"), ("STATUS", "TEXT", 30), ("NOTE", "TEXT", 500)
    ]
    table = common.create_table(gdb, "01_DATABASE_INVENTORY", specs)
    common.insert_rows(table, [item[0] for item in specs], rows)
    report = common.report_file(output_location, u"01_数据库清查结果.txt")
    common.write_tsv(report,
                     [u"序号", u"图层", u"源路径", u"所属要素数据集", u"几何类型",
                      u"要素数", u"字段数", u"坐标系", u"WKID",
                      u"含Z", u"含M", u"空几何数(-1表示未扫描)", u"状态", u"说明"], rows)
    common.final_messages(table, report)


if __name__ == "__main__":
    common.execute_tool(main)
