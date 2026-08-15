# -*- coding: gbk -*-
import arcpy
import gis_check_common as common


def load_rules(path):
    rows = common.read_config_rows(path)
    rules = []
    for index, row in enumerate(rows):
        if index == 0 and row and common.clean_text(row[0]).lower() in (u"图层", u"layer"):
            continue
        if len(row) < 3:
            continue
        while len(row) < 4:
            row.append(u"")
        values_text = common.clean_text(row[2]).replace(u"，", u",")
        rules.append({
            "layer": common.clean_text(row[0]),
            "field": common.clean_text(row[1]),
            "values": set([item.strip() for item in values_text.split(u",") if item.strip()]),
            "values_text": values_text,
            "allow_empty": common.parse_bool(row[3], False)
        })
    return rules


def main():
    source = arcpy.GetParameterAsText(0)
    config_path = arcpy.GetParameterAsText(1)
    output_location = arcpy.GetParameterAsText(2)
    feature_classes = common.list_feature_classes(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    rules = load_rules(config_path)
    result_rows = []
    copied_paths = []

    for feature_class in feature_classes:
        layer_name = common.dataset_name(feature_class)
        layer_key = layer_name.upper()
        layer_rules = [rule for rule in rules if rule["layer"].upper() in (u"*", layer_key)]
        if not layer_rules:
            continue
        fields = common.field_map(feature_class)
        problem_oids = set()
        for rule in layer_rules:
            actual = fields.get(rule["field"].upper())
            if actual is None:
                result_rows.append((layer_name, None, rule["field"], u"MISSING_FIELD", u"",
                                    rule["values_text"], u"配置字段不存在"))
                continue
            cursor = arcpy.da.SearchCursor(feature_class, ["OID@", actual.name])
            try:
                for oid_value, raw_value in cursor:
                    if common.value_is_empty(raw_value):
                        if rule["allow_empty"]:
                            continue
                        issue = u"EMPTY_NOT_ALLOWED"
                        detail = u"不允许空值"
                    else:
                        value_text = common.clean_text(raw_value)
                        if value_text in rule["values"]:
                            continue
                        issue = u"ILLEGAL_VALUE"
                        detail = u"字段值不在合法值列表中"
                    problem_oids.add(int(oid_value))
                    result_rows.append((layer_name, int(oid_value), actual.name, issue,
                                        common.clean_text(raw_value), rule["values_text"], detail))
            finally:
                del cursor
        if problem_oids:
            copied = common.copy_features_by_oids(
                feature_class, problem_oids, gdb, u"03_非法值_%s" % layer_name)
            if copied:
                copied_paths.append(copied)

    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE_OID", "LONG"), ("FIELD_NAME", "TEXT", 128),
        ("ISSUE", "TEXT", 40), ("BAD_VALUE", "TEXT", 500), ("LEGAL_VALUE", "TEXT", 2000),
        ("DETAIL", "TEXT", 500)
    ]
    table = common.create_table(gdb, "03_INVALID_FIELD_VALUES", specs)
    common.insert_rows(table, [item[0] for item in specs], result_rows)
    report = common.report_file(output_location, u"03_字段合法值检查结果.txt")
    common.write_tsv(report,
                     [u"图层", u"源OID", u"字段", u"问题", u"非法值", u"合法值", u"说明"], result_rows)
    common.final_messages(table, report, copied_paths)


if __name__ == "__main__":
    common.execute_tool(main)
