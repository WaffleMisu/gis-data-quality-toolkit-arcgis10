# -*- coding: gbk -*-
import arcpy
import geometry_diagnostics as diagnostics
import gis_check_common as common


def parse_angle_threshold(value):
    text = common.clean_text(value)
    if not text:
        return 15.0
    try:
        threshold = float(text)
    except Exception:
        raise ValueError(u"尖锐角阈值必须是 0 至 180 之间的数字")
    if threshold < 0.0 or threshold > 180.0:
        raise ValueError(u"尖锐角阈值必须在 0 至 180 度之间；填写 0 可关闭检查")
    return threshold


def xy_tolerance(spatial_reference):
    for attribute in ("XYTolerance", "XYResolution"):
        try:
            value = float(getattr(spatial_reference, attribute, 0.0) or 0.0)
            if value > 0:
                return value
        except Exception:
            pass
    return 1.0e-9


def unique_join(values, maximum_length):
    seen = set()
    ordered = []
    for value in values:
        text = common.clean_text(value)
        if text and text not in seen:
            seen.add(text)
            ordered.append(text)
    return u"；".join(ordered)[:maximum_length]


def read_official_problems(feature_class, temp_table):
    arcpy.CheckGeometry_management(feature_class, temp_table)
    fields = common.field_map(temp_table)
    oid_result_field = fields.get(u"FEATURE_ID")
    problem_field = fields.get(u"PROBLEM")
    if not oid_result_field or not problem_field:
        raise ValueError(u"Check Geometry 结果缺少 FEATURE_ID 或 PROBLEM 字段")
    problems = {}
    cursor = arcpy.da.SearchCursor(temp_table, [oid_result_field.name, problem_field.name])
    try:
        for oid_value, problem in cursor:
            if oid_value is None:
                continue
            source_oid = int(oid_value)
            problem_code = common.clean_text(problem) or u"UNKNOWN_GEOMETRY_PROBLEM"
            key = problem_code.upper()
            problems.setdefault(source_oid, {})[key] = problem_code
    finally:
        del cursor
    return problems


def issue_record(problem_code, problem_name, level, advice, locations,
                 threshold=None, detail=u""):
    locations = sorted(locations, key=diagnostics.location_sort_key)
    return {
        "problem_code": common.clean_text(problem_code),
        "problem_name": common.clean_text(problem_name),
        "level": common.clean_text(level),
        "advice": common.clean_text(advice),
        "locations": locations,
        "threshold": threshold,
        "detail": common.clean_text(detail),
    }


def add_error_feature_fields(feature_class, source_oid_field, issue_map):
    requested_specs = [
        ("PROB_CODE", "TEXT", 500), ("PROB_NAME", "TEXT", 500),
        ("PROB_COUNT", "LONG"), ("LOC_PREC", "TEXT", 20),
        ("ADVICE", "TEXT", 1000)
    ]
    actual_names = []
    for spec in requested_specs:
        field_name = spec[0]
        field_type = spec[1]
        length = spec[2] if len(spec) > 2 else None
        actual_name = common.unique_field_name(feature_class, field_name)
        common.add_field(feature_class, actual_name, field_type, length,
                         common.field_alias(field_name))
        actual_names.append(actual_name)

    cursor = arcpy.da.UpdateCursor(feature_class, [source_oid_field] + actual_names)
    try:
        for row in cursor:
            source_oid = int(row[0])
            issues = issue_map.get(source_oid, [])
            all_locations = []
            for issue in issues:
                all_locations.extend(issue["locations"])
            row[1] = unique_join([item["problem_code"] for item in issues], 500)
            row[2] = unique_join([item["problem_name"] for item in issues], 500)
            row[3] = len(issues)
            row[4] = diagnostics.best_precision(all_locations)
            row[5] = unique_join([item["advice"] for item in issues], 1000)
            cursor.updateRow(row)
    finally:
        del cursor


def create_point_output(gdb, layer_name, source_path, spatial_reference, point_records):
    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE", "TEXT", 500), ("SOURCE_OID", "LONG"),
        ("PROB_CODE", "TEXT", 255), ("PROB_NAME", "TEXT", 100),
        ("LOC_PREC", "TEXT", 20), ("PART_NO", "LONG"), ("RING_NO", "LONG"),
        ("ITEM_NO", "LONG"), ("RELATED_NO", "LONG"),
        ("X_COORD", "DOUBLE"), ("Y_COORD", "DOUBLE"),
        ("ANGLE_DEG", "DOUBLE"), ("THRESH_DEG", "DOUBLE"),
        ("ADVICE", "TEXT", 1000), ("DETAIL", "TEXT", 500)
    ]
    output = common.create_point_fc(
        gdb, u"05_GEOMETRY_ERROR_POINTS_%s" % layer_name, spatial_reference, specs)
    fields = [item[0] for item in specs] + ["SHAPE@"]
    insert = arcpy.da.InsertCursor(output, fields)
    try:
        for source_oid, issue, location in point_records:
            x_value = float(location["x"])
            y_value = float(location["y"])
            point_geometry = arcpy.PointGeometry(
                arcpy.Point(x_value, y_value), spatial_reference)
            insert.insertRow((
                layer_name, source_path, source_oid, issue["problem_code"],
                issue["problem_name"], location["precision"], location["part_no"],
                location["ring_no"], location["item_no"], location["related_no"],
                x_value, y_value, location.get("angle"), issue.get("threshold"),
                issue["advice"], location.get("detail", u""), point_geometry
            ))
    finally:
        del insert
    return output


def append_summary_rows(result_rows, layer_name, source_path, source_oid, issues):
    for issue in issues:
        locations = issue["locations"]
        detail = issue["detail"]
        if not detail:
            if locations:
                detail = u"已生成 %s 个定位点" % len(locations)
            else:
                detail = u"该问题无法生成坐标，请按源 OID 定位并人工复核"
        result_rows.append((
            layer_name, source_path, source_oid, issue["problem_code"],
            issue["problem_name"], issue["level"], len(locations),
            diagnostics.best_precision(locations), issue.get("threshold"),
            issue["advice"], detail
        ))


def main():
    source = arcpy.GetParameterAsText(0)
    output_location = arcpy.GetParameterAsText(1)
    angle_threshold = parse_angle_threshold(arcpy.GetParameterAsText(2))
    feature_infos = common.list_feature_class_infos(source, output_location)
    gdb = common.ensure_result_gdb(output_location, source)
    result_rows = []
    output_paths = []

    if angle_threshold == 0:
        common.message(u"尖锐角检查已关闭。")
    else:
        common.message(u"尖锐角检查阈值：小于或等于 %.6g 度。" % angle_threshold)

    for feature_info in feature_infos:
        feature_class = feature_info["path"]
        layer_name = feature_info["name"]
        source_path = common.clean_text(feature_class)
        common.message(u"正在检查几何：%s" % layer_name)
        temp_table = common.temp_path(gdb, "TMP_CHECK_GEOMETRY")
        issue_map = {}
        point_records = []
        stage = u"准备检查"
        last_oid = None
        try:
            stage = u"读取图层描述和空间参考"
            desc = arcpy.Describe(feature_class)
            spatial_reference = desc.spatialReference
            tolerance = xy_tolerance(spatial_reference)
            stage = u"运行 ArcGIS Check Geometry"
            official = read_official_problems(feature_class, temp_table)
            processed_oids = set()
            polygon_input = common.clean_text(getattr(desc, "shapeType", u"")).lower() == u"polygon"
            stage = u"创建源要素读取游标"
            cursor = arcpy.da.SearchCursor(feature_class, ["OID@", "SHAPE@"])
            try:
                for oid_value, geometry in cursor:
                    source_oid = int(oid_value)
                    last_oid = source_oid
                    processed_oids.add(source_oid)
                    issues = []
                    stage = u"定位 ArcGIS 官方几何问题"
                    for problem_code in sorted(official.get(source_oid, {}).values(),
                                               key=lambda item: common.clean_text(item).lower()):
                        problem_name, advice = diagnostics.problem_info(problem_code)
                        locations, degraded = diagnostics.locate_problem(
                            geometry, problem_code, tolerance)
                        detail = degraded
                        if not locations and not common.geometry_is_empty(geometry):
                            fallback = diagnostics.fallback_location(geometry)
                            if fallback is not None:
                                locations = [fallback]
                        issues.append(issue_record(
                            problem_code, problem_name, u"错误", advice, locations,
                            detail=detail))

                    if polygon_input and angle_threshold > 0 and not common.geometry_is_empty(geometry):
                        stage = u"分析尖锐角"
                        sharp_locations = diagnostics.find_sharp_angles(
                            geometry, angle_threshold, tolerance)
                        if sharp_locations:
                            problem_name, advice = diagnostics.sharp_angle_info()
                            issues.append(issue_record(
                                u"SHARP_ANGLE", problem_name, u"警告", advice,
                                sharp_locations, threshold=angle_threshold))

                    if issues:
                        stage = u"汇总当前要素问题"
                        issue_map[source_oid] = issues
                        append_summary_rows(
                            result_rows, layer_name, source_path, source_oid, issues)
                        for issue in issues:
                            for location in issue["locations"]:
                                point_records.append((source_oid, issue, location))
            finally:
                del cursor

            stage = u"补充无法由游标读取的官方问题 OID"
            for source_oid in sorted(set(official.keys()) - processed_oids):
                last_oid = source_oid
                issues = []
                for problem_code in official[source_oid].values():
                    problem_name, advice = diagnostics.problem_info(problem_code)
                    issues.append(issue_record(
                        problem_code, problem_name, u"错误", advice, [],
                        detail=u"Check Geometry 返回了源 OID，但未能读取该源要素"))
                issue_map[source_oid] = issues
                append_summary_rows(result_rows, layer_name, source_path, source_oid, issues)

            if issue_map:
                stage = u"复制问题要素"
                error_features, source_oid_field = common.copy_features_with_source_oid(
                    feature_class, issue_map.keys(), gdb,
                    u"05_GEOMETRY_ERROR_FEATURES_%s" % layer_name)
                if error_features:
                    stage = u"写入问题要素说明字段"
                    add_error_feature_fields(error_features, source_oid_field, issue_map)
                    output_paths.append(error_features)
                stage = u"生成问题定位点"
                point_output = create_point_output(
                    gdb, layer_name, source_path, spatial_reference, point_records)
                output_paths.append(point_output)
                common.message(u"%s：发现 %s 个问题要素，生成 %s 个定位点。" %
                               (layer_name, len(issue_map), len(point_records)))
            else:
                common.message(u"%s：未发现几何问题或尖锐角。" % layer_name)
        except Exception as exc:
            oid_text = common.to_unicode(last_oid) if last_oid is not None else u"尚未读取任何 OID"
            diagnostics_text = common.exception_text(exc)
            failure_detail = u"失败阶段：%s；最后成功读取 OID：%s\n%s" % (
                stage, oid_text, diagnostics_text)
            common.warning(u"%s 几何检查失败。\n%s" % (layer_name, failure_detail))
            result_rows.append((
                layer_name, source_path, last_oid, u"CHECK_FAILED", u"检查执行失败",
                u"错误", 0, u"无位置", angle_threshold,
                u"根据失败阶段、OID、ArcPy 错误消息和 traceback 定位后重新运行。",
                failure_detail[:4000]
            ))
        finally:
            common.delete_if_exists(temp_table)

    result_rows.sort(key=lambda row: (
        common.clean_text(row[0]).lower(), row[2] if row[2] is not None else -1,
        common.clean_text(row[3]).lower()))
    specs = [
        ("LAYER", "TEXT", 128), ("SOURCE", "TEXT", 500), ("SOURCE_OID", "LONG"),
        ("PROB_CODE", "TEXT", 255), ("PROB_NAME", "TEXT", 100),
        ("LEVEL", "TEXT", 20), ("LOC_COUNT", "LONG"), ("LOC_PREC", "TEXT", 20),
        ("THRESH_DEG", "DOUBLE"), ("ADVICE", "TEXT", 1000), ("DETAIL", "TEXT", 4000)
    ]
    table = common.create_table(gdb, "05_GEOMETRY_CHECK", specs)
    common.insert_rows(table, [item[0] for item in specs], result_rows)
    report = common.report_file(output_location, u"05_几何质量检查结果.txt")
    common.write_tsv(
        report,
        [u"图层", u"源路径", u"源OID", u"问题代码", u"问题名称", u"级别",
         u"定位点数", u"定位精度", u"尖锐角阈值", u"处理建议", u"说明"],
        result_rows)
    common.final_messages(table, report, output_paths)


if __name__ == "__main__":
    common.execute_tool(main)
