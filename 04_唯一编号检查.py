# -*- coding: gbk -*-
import arcpy
import gis_check_common as common


def main():
    source = arcpy.GetParameterAsText(0)
    requested_fields = common.split_names(arcpy.GetParameterAsText(1))
    allow_empty = common.parse_bool(arcpy.GetParameterAsText(2), False)
    output_location = arcpy.GetParameterAsText(3)
    if not requested_fields:
        raise ValueError(u"至少填写一个编号字段")
    feature_classes = common.list_feature_classes(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    result_rows = []
    copied_paths = []

    for feature_class in feature_classes:
        layer_name = common.dataset_name(feature_class)
        fields = common.field_map(feature_class)
        missing = [name for name in requested_fields if name.upper() not in fields]
        if missing:
            result_rows.append((layer_name, None, u"MISSING_FIELD", u",".join(missing), 0,
                                u"编号字段不存在，已跳过该图层"))
            continue
        actual_names = [fields[name.upper()].name for name in requested_fields]
        key_oids = {}
        empty_oids = []
        cursor = arcpy.da.SearchCursor(feature_class, ["OID@"] + actual_names)
        try:
            for row in cursor:
                oid_value = int(row[0])
                values = row[1:]
                if any([common.value_is_empty(value) for value in values]):
                    if not allow_empty:
                        empty_oids.append(oid_value)
                    continue
                key = tuple([common.clean_text(value) for value in values])
                key_oids.setdefault(key, []).append(oid_value)
        finally:
            del cursor

        problem_oids = set(empty_oids)
        for oid_value in empty_oids:
            result_rows.append((layer_name, oid_value, u"EMPTY_ID", u"", 1, u"编号字段存在空值"))
        for key, oid_values in key_oids.items():
            if len(oid_values) < 2:
                continue
            key_text = u" | ".join(key)
            for oid_value in oid_values:
                problem_oids.add(oid_value)
                result_rows.append((layer_name, oid_value, u"DUPLICATE_ID", key_text,
                                    len(oid_values), u"编号重复"))
        if problem_oids:
            copied = common.copy_features_by_oids(
                feature_class, problem_oids, gdb, u"04_编号问题_%s" % layer_name)
            if copied:
                copied_paths.append(copied)

    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE_OID", "LONG"), ("ISSUE", "TEXT", 40),
        ("KEY_VALUE", "TEXT", 1000), ("OCCURRENCES", "LONG"), ("DETAIL", "TEXT", 500)
    ]
    table = common.create_table(gdb, "04_UNIQUE_ID_CHECK", specs)
    common.insert_rows(table, [item[0] for item in specs], result_rows)
    report = common.report_file(output_location, u"04_唯一编号检查结果.txt")
    common.write_tsv(report,
                     [u"图层", u"源OID", u"问题", u"编号值", u"重复次数", u"说明"], result_rows)
    common.final_messages(table, report, copied_paths)


if __name__ == "__main__":
    common.execute_tool(main)
