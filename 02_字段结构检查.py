# -*- coding: gbk -*-
import arcpy
import gis_check_common as common


def load_rules(path):
    rows = common.read_config_rows(path)
    rules = []
    for index, row in enumerate(rows):
        if index == 0 and row and common.clean_text(row[0]).lower() in (u"图层", u"layer"):
            continue
        if len(row) < 2:
            continue
        while len(row) < 6:
            row.append(u"")
        rules.append({
            "layer": common.clean_text(row[0]),
            "field": common.clean_text(row[1]),
            "alias": common.clean_text(row[2]),
            "type": common.field_type_key(row[3]),
            "length": common.parse_int(row[4], 0),
            "required": common.parse_bool(row[5], False)
        })
    return rules


def matching_rules(all_rules, layer_name):
    key = common.clean_text(layer_name).upper()
    return [rule for rule in all_rules
            if common.clean_text(rule["layer"]).upper() in (u"*", key)]


def main():
    source = arcpy.GetParameterAsText(0)
    config_path = arcpy.GetParameterAsText(1)
    check_extra = common.parse_bool(arcpy.GetParameterAsText(2), True)
    output_location = arcpy.GetParameterAsText(3)
    feature_classes = common.list_feature_classes(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    all_rules = load_rules(config_path)
    result_rows = []
    problem_features = []

    for feature_class in feature_classes:
        layer_name = common.dataset_name(feature_class)
        rules = matching_rules(all_rules, layer_name)
        if not rules:
            result_rows.append((layer_name, u"", u"RULE", u"有配置", u"无配置",
                                u"警告", u"该图层没有匹配的字段结构规则"))
            continue
        fields = common.field_map(feature_class)
        expected_names = set()
        empty_oids = set()
        for rule in rules:
            expected_names.add(rule["field"].upper())
            actual = fields.get(rule["field"].upper())
            if actual is None:
                detail = u"配置字段缺失；是否必填只控制空值检查，不控制字段是否应存在"
                result_rows.append((layer_name, rule["field"], u"MISSING_FIELD",
                                    u"字段存在", u"字段不存在", u"错误", detail))
                continue
            if rule["alias"] and common.clean_text(actual.aliasName) != rule["alias"]:
                result_rows.append((layer_name, actual.name, u"FIELD_ALIAS", rule["alias"],
                                    actual.aliasName, u"错误", u"字段别名不一致"))
            actual_type = common.field_type_key(actual.type)
            if rule["type"] and actual_type != rule["type"]:
                result_rows.append((layer_name, actual.name, u"FIELD_TYPE", rule["type"],
                                    actual_type, u"错误", u"字段类型不一致"))
            if rule["length"] > 0 and actual_type == u"STRING" and int(actual.length) != rule["length"]:
                result_rows.append((layer_name, actual.name, u"TEXT_LENGTH", rule["length"],
                                    actual.length, u"错误", u"文本长度不一致"))
            if rule["required"]:
                field_empty_oids = set()
                cursor = arcpy.da.SearchCursor(feature_class, ["OID@", actual.name])
                try:
                    for oid_value, field_value in cursor:
                        if common.value_is_empty(field_value):
                            field_empty_oids.add(int(oid_value))
                finally:
                    del cursor
                empty_oids.update(field_empty_oids)
                if field_empty_oids:
                    result_rows.append((layer_name, actual.name, u"EMPTY_REQUIRED", u"无空值",
                                        len(field_empty_oids), u"错误", u"必填字段存在空值"))
        if check_extra:
            for actual in arcpy.ListFields(feature_class):
                if common.is_system_field(actual):
                    continue
                if common.clean_text(actual.name).upper() not in expected_names:
                    result_rows.append((layer_name, actual.name, u"EXTRA_FIELD", u"配置中不存在",
                                        actual.aliasName, u"警告", u"检测到多余字段"))
        if empty_oids:
            copied = common.copy_features_by_oids(
                feature_class, empty_oids, gdb, u"02_必填空值_%s" % layer_name)
            if copied:
                problem_features.append(copied)

    specs = [
        ("LAYER", "TEXT", 128), ("FIELD_NAME", "TEXT", 128), ("CHECK_ITEM", "TEXT", 40),
        ("EXPECTED", "TEXT", 500), ("ACTUAL", "TEXT", 500), ("LEVEL", "TEXT", 20),
        ("DETAIL", "TEXT", 500)
    ]
    table = common.create_table(gdb, "02_FIELD_SCHEMA_CHECK", specs)
    common.insert_rows(table, [item[0] for item in specs], result_rows)
    report = common.report_file(output_location, u"02_字段结构检查结果.txt")
    common.write_tsv(report,
                     [u"图层", u"字段", u"检查项", u"应为", u"实际", u"级别", u"说明"], result_rows)
    common.final_messages(table, report, problem_features)


if __name__ == "__main__":
    common.execute_tool(main)
