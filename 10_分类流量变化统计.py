# -*- coding: gbk -*-
import math

import arcpy
import gis_check_common as common


def add_flow(grouped, before_value, after_value, area_m2):
    key = (before_value, after_value)
    item = grouped.setdefault(key, [0, 0.0])
    item[0] += 1
    item[1] += float(area_m2 or 0.0)


def make_rows(layer_name, source_path, grouped, minimum_count, minimum_mu):
    total_count = sum([item[0] for item in grouped.values()])
    total_area = sum([item[1] for item in grouped.values()])
    rows = []
    ordered = sorted(grouped.items(), key=lambda item: (-item[1][1], item[0][0], item[0][1]))
    for key, values in ordered:
        before_value, after_value = key
        count_value, area_m2 = values
        area_mu = area_m2 / 666.6666666667
        threshold_enabled = minimum_count > 0 or minimum_mu > 0
        is_warning = threshold_enabled and (
            (minimum_count > 0 and count_value >= minimum_count) or
            (minimum_mu > 0 and area_mu >= minimum_mu)
        )
        rows.append((layer_name, source_path, before_value, after_value, count_value,
                     area_m2, area_m2 / 10000.0, area_mu,
                     common.percent(count_value, total_count), common.percent(area_m2, total_area),
                     u"是" if is_warning else u"否"))
    return rows


def main():
    source = arcpy.GetParameterAsText(0)
    before_field_name = common.clean_text(arcpy.GetParameterAsText(1))
    after_field_name = common.clean_text(arcpy.GetParameterAsText(2))
    area_field_name = common.clean_text(arcpy.GetParameterAsText(3))
    area_unit = arcpy.GetParameterAsText(4) or u"平方米"
    include_unchanged = common.parse_bool(arcpy.GetParameterAsText(5), False)
    minimum_count = common.parse_int(arcpy.GetParameterAsText(6), 0)
    minimum_mu = common.parse_float(arcpy.GetParameterAsText(7), 0.0)
    output_location = arcpy.GetParameterAsText(8)
    if not before_field_name or not after_field_name:
        raise ValueError(u"变更前分类字段和变更后分类字段不能为空")
    if minimum_count < 0 or minimum_mu < 0.0:
        raise ValueError(u"大流量提醒最小条数和最小面积不能小于 0")

    feature_classes = common.list_feature_classes(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    factor = common.area_factor_to_m2(area_unit) if area_field_name else 1.0
    all_grouped = {}
    layer_rows = []
    skipped_rows = []

    for feature_class in feature_classes:
        layer_name = common.dataset_name(feature_class)
        try:
            common.require_polygon(feature_class)
        except Exception:
            skipped_rows.append((layer_name, common.clean_text(feature_class), u"不是面图层"))
            continue
        fields = common.field_map(feature_class)
        before_field = fields.get(before_field_name.upper())
        after_field = fields.get(after_field_name.upper())
        if before_field is None or after_field is None:
            missing = []
            if before_field is None:
                missing.append(before_field_name)
            if after_field is None:
                missing.append(after_field_name)
            skipped_rows.append((layer_name, common.clean_text(feature_class),
                                 u"缺少字段：%s" % u",".join(missing)))
            common.warning(u"%s 缺少分类字段，已跳过。" % layer_name)
            continue
        area_field = fields.get(area_field_name.upper()) if area_field_name else None
        if area_field_name and area_field is None:
            skipped_rows.append((layer_name, common.clean_text(feature_class),
                                 u"缺少面积字段：%s" % area_field_name))
            common.warning(u"%s 缺少面积字段，已跳过。" % layer_name)
            continue
        if not area_field:
            common.warn_if_area_not_metres(feature_class)
        cursor_fields = [before_field.name, after_field.name,
                         area_field.name if area_field else "SHAPE@AREA"]
        grouped = {}
        invalid_area_count = 0
        cursor = arcpy.da.SearchCursor(feature_class, cursor_fields)
        try:
            for before_raw, after_raw, area_raw in cursor:
                before_value = common.clean_text(before_raw) or u"<空>"
                after_value = common.clean_text(after_raw) or u"<空>"
                if not include_unchanged and before_value == after_value:
                    continue
                try:
                    area_m2 = float(area_raw or 0.0) * factor
                    if area_m2 < 0.0 or math.isnan(area_m2) or math.isinf(area_m2):
                        raise ValueError("invalid area")
                except Exception:
                    area_m2 = 0.0
                    invalid_area_count += 1
                add_flow(grouped, before_value, after_value, area_m2)
                add_flow(all_grouped, before_value, after_value, area_m2)
        finally:
            del cursor
        if invalid_area_count:
            common.warning(u"%s 有 %s 条面积值无法转换、为负数或非有限值，面积按 0 统计。" %
                           (layer_name, invalid_area_count))
        layer_rows.extend(make_rows(layer_name, common.clean_text(feature_class), grouped,
                                    minimum_count, minimum_mu))

    all_rows = make_rows(u"<全库汇总>", common.clean_text(source), all_grouped,
                         minimum_count, minimum_mu)
    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE", "TEXT", 500),
        ("BEFORE_CAT", "TEXT", 100), ("AFTER_CAT", "TEXT", 100),
        ("FEAT_COUNT", "LONG"), ("AREA_M2", "DOUBLE"), ("AREA_HA", "DOUBLE"),
        ("AREA_MU", "DOUBLE"), ("COUNT_PCT", "DOUBLE"), ("AREA_PCT", "DOUBLE"),
        ("WARNING", "TEXT", 4)
    ]
    layer_table = common.create_table(gdb, "10_FLOW_BY_LAYER", specs)
    common.insert_rows(layer_table, [item[0] for item in specs], layer_rows)
    all_table = common.create_table(gdb, "10_FLOW_ALL_DATABASE", specs)
    common.insert_rows(all_table, [item[0] for item in specs], all_rows)

    skipped_specs = [("LAYER", "TEXT", 128), ("SOURCE", "TEXT", 500), ("REASON", "TEXT", 500)]
    skipped_table = common.create_table(gdb, "10_FLOW_SKIPPED_LAYERS", skipped_specs)
    common.insert_rows(skipped_table, [item[0] for item in skipped_specs], skipped_rows)

    report_rows = layer_rows + all_rows
    report = common.report_file(output_location, u"10_分类流量变化统计结果.txt")
    common.write_tsv(report,
                     [u"图层/范围", u"源路径", u"变更前分类", u"变更后分类", u"条数",
                      u"面积平方米", u"面积公顷", u"面积亩", u"条数占比%", u"面积占比%",
                      u"大流量提醒"], report_rows)
    common.message(u"逐图层统计：%s" % layer_table)
    common.message(u"全库总汇总：%s" % all_table)
    common.message(u"跳过图层：%s" % skipped_table)
    common.message(u"文本报告：%s" % report)


if __name__ == "__main__":
    common.execute_tool(main)
