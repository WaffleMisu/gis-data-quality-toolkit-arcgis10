# -*- coding: gbk -*-
import codecs
import glob
import imp
import os
import sys
import tempfile

import arcpy


PACKAGE = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
if not isinstance(PACKAGE, unicode):
    PACKAGE = PACKAGE.decode(sys.getfilesystemencoding() or "mbcs")
sys.path.insert(0, PACKAGE)

import geometry_diagnostics as geometry_checks
import gis_check_common as common


def polygon(x1, y1, x2, y2):
    points = arcpy.Array([
        arcpy.Point(x1, y1), arcpy.Point(x2, y1), arcpy.Point(x2, y2),
        arcpy.Point(x1, y2), arcpy.Point(x1, y1)
    ])
    return arcpy.Polygon(points, arcpy.SpatialReference(3857))


def polygon_from_points(points):
    array = arcpy.Array([arcpy.Point(x_value, y_value) for x_value, y_value in points])
    return arcpy.Polygon(array, arcpy.SpatialReference(3857))


class FakePoint(object):
    def __init__(self, x_value, y_value):
        self.X = x_value
        self.Y = y_value


class FakeGeometry(object):
    def __init__(self, points):
        self.partCount = 1
        self.points = []
        for item in points:
            if item is None:
                self.points.append(None)
            else:
                self.points.append(FakePoint(item[0], item[1]))

    def getPart(self, index):
        return self.points


class UnprintableTestError(Exception):
    def __unicode__(self):
        raise UnicodeError("unicode conversion failed")

    def __str__(self):
        raise UnicodeError("string conversion failed")

    def __repr__(self):
        raise UnicodeError("repr conversion failed")


def create_fc(gdb, name, field_specs, rows):
    path = os.path.join(gdb, name)
    arcpy.CreateFeatureclass_management(gdb, name, "POLYGON", "", "DISABLED", "DISABLED",
                                        arcpy.SpatialReference(3857))
    for field_name, field_type, length in field_specs:
        if field_type == "TEXT":
            arcpy.AddField_management(path, field_name, field_type, field_alias=field_name,
                                      field_length=length)
        else:
            arcpy.AddField_management(path, field_name, field_type, field_alias=field_name)
    fields = [item[0] for item in field_specs] + ["SHAPE@"]
    cursor = arcpy.da.InsertCursor(path, fields)
    try:
        for row in rows:
            cursor.insertRow(row)
    finally:
        del cursor
    return path


def run_tool(file_name, parameters):
    print("RUN " + file_name.encode("gbk", "replace"))
    sys.stdout.flush()
    path = os.path.join(PACKAGE, file_name)
    module_name = "test_tool_" + file_name[:2]
    module = imp.load_source(module_name, path.encode(sys.getfilesystemencoding() or "mbcs"))
    original = arcpy.GetParameterAsText
    arcpy.GetParameterAsText = lambda index: parameters[index] if index < len(parameters) else ""
    try:
        module.main()
    finally:
        arcpy.GetParameterAsText = original
    print("PASS " + file_name.encode("gbk", "replace"))
    sys.stdout.flush()
    return module


class TestMessages(object):
    def __init__(self):
        self.errors = []

    def addErrorMessage(self, value):
        text = unicode(value)
        self.errors.append(text)
        print(text.encode("gbk", "replace"))


def run_toolbox_tool(tool_class, values):
    tool = tool_class()
    parameters = tool.getParameterInfo()
    assert len(parameters) == len(values)
    for parameter, value in zip(parameters, values):
        parameter.value = value
    print("RUN PYT " + tool.label.encode("gbk", "replace"))
    sys.stdout.flush()
    tool.execute(parameters, TestMessages())
    print("PASS PYT " + tool.label.encode("gbk", "replace"))
    sys.stdout.flush()


def count(path):
    return int(arcpy.GetCount_management(path).getOutput(0))


def assert_chinese_aliases(dataset, field_names):
    fields = dict((field.name.upper(), field) for field in arcpy.ListFields(dataset))
    for field_name in field_names:
        field = fields[field_name.upper()]
        alias = unicode(field.aliasName)
        assert alias != unicode(field.name), (dataset, field_name, alias)
        assert any(ord(character) > 127 for character in alias), (dataset, field_name, alias)


def main():
    gbk_safe = common.gbk_safe_text(u"诊断字符：\u20ac")
    assert u"\u20ac" not in gbk_safe
    assert u"\\u20ac" in gbk_safe
    gbk_safe.encode("gbk")

    try:
        raise UnprintableTestError(u"隐藏的原始参数")
    except UnprintableTestError as exc:
        converted_exception = common.to_unicode(exc)
        detailed_exception = common.exception_text(exc)
    assert u"<无法转换>" not in converted_exception
    assert u"UnprintableTestError" in converted_exception
    assert u"异常类型：UnprintableTestError" in detailed_exception
    assert u"隐藏的原始参数" in detailed_exception
    assert u"Python traceback：" in detailed_exception

    temp_root = tempfile.mkdtemp(prefix="gis_check_py27_")
    input_gdb = os.path.join(temp_root, "input.gdb")
    arcpy.CreateFileGDB_management(temp_root, "input.gdb")
    output_folder = os.path.join(temp_root, "results")
    os.mkdir(output_folder)

    old_fc = create_fc(
        input_gdb, "OLD_A",
        [("PID", "TEXT", 20), ("CATEGORY_CODE", "TEXT", 20)],
        [(u"1", u"A01", polygon(0, 0, 10, 10)),
         (u"2", u"A02", polygon(10, 0, 20, 10))])
    new_fc = create_fc(
        input_gdb, "NEW_B",
        [("PID", "TEXT", 20), ("CATEGORY_CODE", "TEXT", 20)],
        [(u"1", u"B01", polygon(0, 0, 9, 10)),
         (u"2", u"B03", polygon(10, 0, 20, 10)),
         (u"3", u"B02", polygon(30, 0, 35, 10))])
    main_fc = create_fc(
        input_gdb, "MAIN_LAYER",
        [("FEATURE_ID", "TEXT", 20), ("BEFORE_CODE", "TEXT", 20),
         ("AFTER_CODE", "TEXT", 20), ("AREA_M2", "DOUBLE", 0),
         ("AREA_TEXT", "TEXT", 20)],
        [(u"A", u"A01", u"B01", 100.0, u"100", polygon(0, 20, 10, 30)),
         (u"A", u"A01", u"B02", 80.0, u"abc", polygon(8, 20, 16, 30)),
         (u"", u"A02", u"B03", 99.0, u"", polygon(20, 20, 30, 30))])
    mapped_oid_field = common._source_oid_field_map(main_fc, u"SOURCE_OID").outputField
    assert common.clean_text(mapped_oid_field.type).upper() in (u"INTEGER", u"LONG")
    assert int(mapped_oid_field.precision) >= 10
    sharp = create_fc(
        input_gdb, "SHARP",
        [("NAME", "TEXT", 20)],
        [(u"acute", polygon_from_points(
            [(0, 40), (10, 40), (0, 40.1), (0, 40)]))])

    feature_dataset = os.path.join(input_gdb, "NESTED_DATASET")
    arcpy.CreateFeatureDataset_management(
        input_gdb, "NESTED_DATASET", arcpy.SpatialReference(3857))
    nested_fc = create_fc(
        feature_dataset, "NESTED_FC", [("NAME", "TEXT", 20)],
        [(u"nested", polygon(40, 0, 45, 5))])
    empty_feature_dataset = os.path.join(input_gdb, "Dataset")
    arcpy.CreateFeatureDataset_management(
        input_gdb, "Dataset", arcpy.SpatialReference(3857))

    assert common.result_gdb_name(input_gdb) == u"input_检查结果.gdb"
    assert common.result_gdb_name(nested_fc) == u"input_检查结果.gdb"
    assert common.result_gdb_name(old_fc, new_fc) == u"input_检查结果.gdb"
    explicit_result_gdb = os.path.join(output_folder, u"手工指定结果.gdb")
    assert common.ensure_result_gdb(
        explicit_result_gdb, input_gdb) == explicit_result_gdb
    assert arcpy.Exists(explicit_result_gdb)
    arcpy.Delete_management(explicit_result_gdb)

    mixed_folder = os.path.join(temp_root, "mixed_source")
    os.mkdir(mixed_folder)
    folder_shape = create_fc(
        mixed_folder, "FOLDER_FC.shp", [("NAME", "TEXT", 20)],
        [(u"shape", polygon(50, 0, 55, 5))])
    nested_gdb = os.path.join(mixed_folder, "nested.gdb")
    arcpy.CreateFileGDB_management(mixed_folder, "nested.gdb")
    nested_gdb_fc = create_fc(
        nested_gdb, "GDB_FC", [("NAME", "TEXT", 20)],
        [(u"gdb", polygon(60, 0, 65, 5))])
    empty_folder = os.path.join(temp_root, "empty_source")
    os.mkdir(empty_folder)

    toolbox_path = os.path.join(PACKAGE, u"GIS数据质量检查工具箱.pyt")
    toolbox_module = imp.load_source(
        "gis_quality_toolbox_test",
        toolbox_path.encode(sys.getfilesystemencoding() or "mbcs"))
    toolbox = toolbox_module.Toolbox()
    assert len(toolbox.tools) == 10
    assert [len(tool().getParameterInfo()) for tool in toolbox.tools] == [3, 4, 3, 4, 3, 5, 4, 8, 4, 9]

    original_da_walk = arcpy.da.Walk
    walk_calls = [0]
    def forbidden_walk(*args, **kwargs):
        walk_calls[0] += 1
        raise AssertionError("arcpy.da.Walk must not be used by inventory")
    try:
        arcpy.da.Walk = forbidden_walk
        inventory_infos = common.list_feature_class_infos(input_gdb)
    finally:
        arcpy.da.Walk = original_da_walk
    assert walk_calls[0] == 0
    assert not os.path.isfile(feature_dataset)
    assert len(inventory_infos) == 5
    assert [item["name"] for item in inventory_infos[:4]] == [u"MAIN_LAYER", u"NEW_B", u"OLD_A", u"SHARP"]
    assert inventory_infos[4]["name"] == u"NESTED_FC"
    assert inventory_infos[4]["feature_dataset"] == u"NESTED_DATASET"

    original_list_feature_classes = arcpy.ListFeatureClasses
    try:
        arcpy.ListFeatureClasses = lambda *args, **kwargs: []
        describe_only_infos = common.list_feature_class_infos(input_gdb)
    finally:
        arcpy.ListFeatureClasses = original_list_feature_classes
    assert len(describe_only_infos) == 5
    assert sorted([item["name"] for item in describe_only_infos]) == [
        u"MAIN_LAYER", u"NESTED_FC", u"NEW_B", u"OLD_A", u"SHARP"]

    original_enumerator = common._enumerate_input_feature_infos
    retry_calls = [0]
    def empty_once(catalog, data_type_key, diagnostics):
        retry_calls[0] += 1
        if retry_calls[0] == 1:
            return []
        return original_enumerator(catalog, data_type_key, diagnostics)
    try:
        common._enumerate_input_feature_infos = empty_once
        retry_infos = common.list_feature_class_infos(input_gdb)
    finally:
        common._enumerate_input_feature_infos = original_enumerator
    assert retry_calls[0] == 2 and len(retry_infos) == 5

    dataset_infos = common.list_feature_class_infos(feature_dataset)
    assert len(dataset_infos) == 1
    assert os.path.normcase(dataset_infos[0]["path"]) == os.path.normcase(nested_fc)
    assert common.is_feature_dataset_in_parent_workspace(empty_feature_dataset)
    assert common.describe_input(empty_feature_dataset)["data_type"] == u"FeatureDataset"
    try:
        common.list_feature_class_infos(empty_feature_dataset)
        raise AssertionError("empty feature dataset should fail")
    except ValueError as exc:
        assert u"要素数据集存在，但内部未发现要素类" in common.to_unicode(exc)
    assert not os.path.isfile(empty_feature_dataset)

    with open(empty_feature_dataset, "wb"):
        pass
    arcpy.ClearWorkspaceCache_management(input_gdb)
    try:
        shadow_info = common.describe_input(empty_feature_dataset)
        assert shadow_info["feature_dataset_shadow_file"]
        assert shadow_info["feature_dataset_shadow_size"] == 0
        for shadow_source in (empty_feature_dataset, input_gdb):
            try:
                common.list_feature_class_infos(shadow_source)
                raise AssertionError("shadow file should fail")
            except ValueError as exc:
                assert u"同名的普通文件" in common.to_unicode(exc)
            assert os.path.isfile(empty_feature_dataset)
            assert os.path.getsize(empty_feature_dataset) == 0
    finally:
        os.remove(empty_feature_dataset)
        arcpy.ClearWorkspaceCache_management(input_gdb)

    with open(empty_feature_dataset, "wb") as stream:
        stream.write("x")
    arcpy.ClearWorkspaceCache_management(input_gdb)
    try:
        try:
            common.list_feature_class_infos(
                empty_feature_dataset, output_folder)
            raise AssertionError("nonzero shadow file should fail")
        except ValueError as exc:
            assert u"不是 0 字节" in common.to_unicode(exc)
        assert os.path.getsize(empty_feature_dataset) == 1
    finally:
        os.remove(empty_feature_dataset)
        arcpy.ClearWorkspaceCache_management(input_gdb)

    with open(feature_dataset, "wb"):
        pass
    arcpy.ClearWorkspaceCache_management(input_gdb)
    try:
        repaired_infos = common.list_feature_class_infos(input_gdb, output_folder)
        assert len(repaired_infos) == 5
        assert os.path.isfile(feature_dataset)
        assert os.path.getsize(feature_dataset) == 0
        repair_gdbs = glob.glob(os.path.join(
            output_folder, "input_*_*.gdb"))
        repair_gdbs = [path for path in repair_gdbs
                       if u"修复副本" in common.to_unicode(os.path.basename(path))]
        assert len(repair_gdbs) == 1
        repaired_gdb = repair_gdbs[0]
        repaired_gdb_key = os.path.normcase(common.to_unicode(repaired_gdb))
        assert all(os.path.normcase(common.to_unicode(item["path"])).startswith(
            repaired_gdb_key) for item in repaired_infos)
        assert not os.path.isfile(os.path.join(repaired_gdb, "NESTED_DATASET"))

        direct_repaired_infos = common.list_feature_class_infos(
            feature_dataset, output_folder)
        assert len(direct_repaired_infos) == 1
        assert direct_repaired_infos[0]["name"] == u"NESTED_FC"
        assert os.path.isfile(feature_dataset)
        all_repair_gdbs = glob.glob(os.path.join(
            output_folder, "input_*_*.gdb"))
        all_repair_gdbs = [path for path in all_repair_gdbs
                           if u"修复副本" in common.to_unicode(os.path.basename(path))]
        assert len(all_repair_gdbs) == 2
    finally:
        os.remove(feature_dataset)
        arcpy.ClearWorkspaceCache_management(input_gdb)
    folder_infos = common.list_feature_class_infos(mixed_folder)
    assert sorted([item["name"] for item in folder_infos]) == [u"FOLDER_FC", u"GDB_FC"]
    try:
        common.list_feature_class_infos(empty_folder)
        raise AssertionError("empty folder should fail")
    except ValueError:
        pass

    concave_ring = [(0.0, -100.0), (10.0, -100.0), (10.0, 10.0),
                    (5.0, -50.0), (0.0, 10.0)]
    concave_locations = geometry_checks.sharp_angles_in_ring(
        concave_ring, False, 15.0)
    assert 4 not in [item["item_no"] for item in concave_locations]

    bow_tie = FakeGeometry([(0, 0), (10, 10), (0, 10), (10, 0), (0, 0)])
    intersections, degraded = geometry_checks.find_self_intersections(bow_tie)
    assert not degraded and len(intersections) == 1
    assert intersections[0]["precision"] == u"精确"
    short_ring = FakeGeometry([(0, 0), (0.0001, 0), (1, 1), (0, 0)])
    short_locations = geometry_checks.find_short_segments(short_ring, 0.001)
    assert short_locations and short_locations[0]["precision"] == u"候选"
    open_ring = FakeGeometry([(0, 0), (1, 0), (1, 1)])
    assert geometry_checks.find_unclosed_rings(open_ring)
    assert geometry_checks.fallback_location(None) is None
    fallback = geometry_checks.fallback_location(polygon(0, 0, 1, 1))
    assert fallback and fallback["precision"] == u"要素级"
    assert geometry_checks.best_precision([]) == u"无位置"

    schema_config = os.path.join(temp_root, "schema.txt")
    with codecs.open(schema_config, "w", "gbk") as stream:
        stream.write(u"图层|字段名|字段别名|字段类型|长度|是否必填\n")
        stream.write(u"MAIN_LAYER|FEATURE_ID|FEATURE_ID|String|20|是\n")
        stream.write(u"MAIN_LAYER|BEFORE_CODE|BEFORE_CODE|String|20|是\n")
        stream.write(u"MAIN_LAYER|OPTIONAL_X||String|20|否\n")
    value_config = os.path.join(temp_root, "values.txt")
    with codecs.open(value_config, "w", "gbk") as stream:
        stream.write(u"图层|字段名|合法值|允许空值\n")
        stream.write(u"MAIN_LAYER|AFTER_CODE|B01,B02|否\n")

    empty_tool = toolbox_module.DatabaseInventory()
    empty_parameters = empty_tool.getParameterInfo()
    for parameter, value in zip(
            empty_parameters, [empty_feature_dataset, output_folder, False]):
        parameter.value = value
    empty_messages = TestMessages()
    try:
        empty_tool.execute(empty_parameters, empty_messages)
        raise AssertionError("empty feature dataset toolbox run should fail")
    except arcpy.ExecuteError:
        pass
    assert any(u"要素数据集存在，但内部未发现要素类" in item
               for item in empty_messages.errors)

    run_toolbox_tool(
        toolbox_module.DatabaseInventory, [input_gdb, output_folder, True])
    run_tool(u"02_字段结构检查.py", [main_fc, schema_config, "true", output_folder])
    run_tool(u"03_字段合法值检查.py", [main_fc, value_config, output_folder])
    run_tool(u"04_唯一编号检查.py", [main_fc, "FEATURE_ID", "false", output_folder])
    geometry_module = run_tool(u"05_几何质量检查.py", [sharp, output_folder, "15"])
    assert geometry_module.parse_angle_threshold("") == 15.0
    assert geometry_module.parse_angle_threshold("0") == 0.0
    for bad_threshold in ("-1", "181", "abc"):
        try:
            geometry_module.parse_angle_threshold(bad_threshold)
            raise AssertionError("invalid angle threshold should fail")
        except ValueError:
            pass

    diagnostic_folder = os.path.join(temp_root, "geometry_diagnostic_results")
    os.mkdir(diagnostic_folder)
    original_get_parameter = arcpy.GetParameterAsText
    original_problem_reader = geometry_module.read_official_problems
    arcpy.GetParameterAsText = lambda index: [sharp, diagnostic_folder, "15"][index]
    def raise_unprintable_error(feature_class, temp_table):
        raise UnprintableTestError(u"Check Geometry 隐藏参数")
    try:
        geometry_module.read_official_problems = raise_unprintable_error
        geometry_module.main()
    finally:
        geometry_module.read_official_problems = original_problem_reader
        arcpy.GetParameterAsText = original_get_parameter
    diagnostic_table = os.path.join(
        diagnostic_folder, u"input_检查结果.gdb", "R05_GEOMETRY_CHECK")
    diagnostic_rows = list(arcpy.da.SearchCursor(
        diagnostic_table, ["PROB_CODE", "DETAIL"]))
    assert len(diagnostic_rows) == 1 and diagnostic_rows[0][0] == u"CHECK_FAILED"
    diagnostic_detail = diagnostic_rows[0][1]
    assert u"失败阶段：运行 ArcGIS Check Geometry" in diagnostic_detail
    assert u"异常类型：UnprintableTestError" in diagnostic_detail
    assert u"Check Geometry 隐藏参数" in diagnostic_detail
    assert u"Python traceback：" in diagnostic_detail
    assert u"raise_unprintable_error" in diagnostic_detail

    area_module = run_tool(
        u"06_面积字段检查.py", [main_fc, "AREA_TEXT", u"平方米", "0.01", output_folder])
    assert area_module.parse_tolerance("") == 0.01
    for bad_tolerance in ("-1", "abc"):
        try:
            area_module.parse_tolerance(bad_tolerance)
            raise AssertionError("invalid area tolerance should fail")
        except ValueError:
            pass
    overlap_module = run_tool(u"07_重叠与缝隙检查.py", [main_fc, "", "0.01", output_folder])
    assert overlap_module.parse_minimum_area("") == 0.0
    try:
        overlap_module.parse_minimum_area("-1")
        raise AssertionError("negative minimum area should fail")
    except ValueError:
        pass
    change_module = run_tool(u"08_版本前后对比与占比.py",
                             [old_fc, new_fc, "PID", "PID", "CATEGORY_CODE",
                              "99.99", "1.0", output_folder])
    assert change_module.parse_geometry_threshold("") == 99.99
    assert change_module.parse_min_overlap_area("") == 1.0
    assert change_module.parse_compare_fields("A;B,C") == [u"A", u"B", u"C"]
    assert change_module.safe_percent(120.0, 100.0) == 100.0
    assert not change_module.values_differ("1", "1.0")
    for bad_threshold in ("-1", "100.01", "abc"):
        try:
            change_module.parse_geometry_threshold(bad_threshold)
            raise AssertionError("invalid geometry threshold should fail")
        except ValueError:
            pass
    for bad_area in ("-1", "abc"):
        try:
            change_module.parse_min_overlap_area(bad_area)
            raise AssertionError("invalid minimum overlap area should fail")
        except ValueError:
            pass
    ab_output = os.path.join(input_gdb, "AB_RESULT")
    ab_a_output = os.path.join(input_gdb, "AB_A_RESULT")
    run_tool(u"09_AB图层占比.py", [old_fc, new_fc, ab_output, ab_a_output])

    ratio_gdb = os.path.join(temp_root, "ratio.gdb")
    arcpy.CreateFileGDB_management(temp_root, "ratio.gdb")
    ratio_a = create_fc(
        ratio_gdb, "RATIO_A", [("NAME", "TEXT", 20)],
        [(u"A1", polygon(0, 60, 10, 70)),
         (u"A2", polygon(10, 60, 20, 70)),
         (u"A3", polygon(20, 60, 30, 70))])
    ratio_b = create_fc(
        ratio_gdb, "RATIO_B", [("NAME", "TEXT", 20)],
        [(u"B1", polygon(0, 60, 6, 70)),
         (u"B2", polygon(4, 60, 8, 70)),
         (u"B3", polygon(8, 60, 12, 70)),
         (u"B4", polygon(10, 60, 15, 70))])
    ratio_b_output = os.path.join(ratio_gdb, "RATIO_B_RESULT")
    ratio_a_output = os.path.join(ratio_gdb, "RATIO_A_RESULT")
    run_tool(u"09_AB图层占比.py",
             [ratio_a, ratio_b, ratio_b_output, ratio_a_output])
    run_tool(u"10_分类流量变化统计.py",
             [main_fc, "BEFORE_CODE", "AFTER_CODE", "", u"亩", "false", "1", "0", output_folder])

    result_gdb = os.path.join(output_folder, u"input_检查结果.gdb")
    required = [
        "01_DATABASE_INVENTORY", "02_FIELD_SCHEMA_CHECK", "03_INVALID_FIELD_VALUES",
        "04_UNIQUE_ID_CHECK", "05_GEOMETRY_CHECK", "06_AREA_FIELD_CHECK",
        "07_OVERLAP_GAP_CHECK", u"08_新增_NEW_B", u"08_灭失_OLD_A",
        u"08_属性变化_NEW_B", u"08_拆分合并_NEW_B",
        "10_FLOW_BY_LAYER", "10_FLOW_ALL_DATABASE"
    ]
    for name in required:
        path = os.path.join(result_gdb, u"R" + name)
        assert arcpy.Exists(path), path
    inventory_table = os.path.join(result_gdb, "R01_DATABASE_INVENTORY")
    assert count(inventory_table) == 5
    inventory_rows = sorted(list(arcpy.da.SearchCursor(
        inventory_table, ["SEQ_NO", "LAYER", "FEATURE_DS"])), key=lambda row: row[0])
    assert [row[0] for row in inventory_rows] == [1, 2, 3, 4, 5]
    assert inventory_rows[-1][1:] == (u"NESTED_FC", u"NESTED_DATASET")

    geometry_table = os.path.join(result_gdb, "R05_GEOMETRY_CHECK")
    geometry_points = os.path.join(result_gdb, "R05_GEOMETRY_ERROR_POINTS_SHARP")
    geometry_features = os.path.join(result_gdb, "R05_GEOMETRY_ERROR_FEATURES_SHARP")
    assert arcpy.Exists(geometry_points) and count(geometry_points) >= 1
    assert arcpy.Exists(geometry_features) and count(geometry_features) == 1
    geometry_codes = [row[0] for row in arcpy.da.SearchCursor(geometry_table, ["PROB_CODE"])]
    assert u"SHARP_ANGLE" in geometry_codes
    assert_chinese_aliases(geometry_table, [
        "LAYER", "SOURCE_OID", "PROB_CODE", "PROB_NAME", "LOC_PREC", "ADVICE"])
    assert_chinese_aliases(geometry_points, [
        "SOURCE_OID", "PROB_NAME", "X_COORD", "Y_COORD", "ANGLE_DEG", "ADVICE"])
    source_oid_aliases = [field.aliasName for field in arcpy.ListFields(geometry_features)
                          if field.aliasName == u"源要素OID"]
    assert source_oid_aliases
    assert common.find_field(geometry_features, "NAME") is not None
    assert list(arcpy.da.SearchCursor(geometry_features, ["NAME"]))[0][0] == u"acute"
    assert count(os.path.join(result_gdb, "R03_INVALID_FIELD_VALUES")) == 1
    assert count(os.path.join(result_gdb, "R04_UNIQUE_ID_CHECK")) == 3
    assert count(os.path.join(result_gdb, "R06_AREA_FIELD_CHECK")) >= 1
    assert count(os.path.join(result_gdb, "R07_OVERLAP_GAP_CHECK")) >= 1
    assert count(os.path.join(result_gdb, "R10_FLOW_ALL_DATABASE")) == 3

    schema_table = os.path.join(result_gdb, "R02_FIELD_SCHEMA_CHECK")
    missing_optional = list(arcpy.da.SearchCursor(
        schema_table, ["FIELD_NAME", "CHECK_ITEM"],
        "FIELD_NAME = 'OPTIONAL_X' AND CHECK_ITEM = 'MISSING_FIELD'"))
    assert len(missing_optional) == 1
    area_table = os.path.join(result_gdb, "R06_AREA_FIELD_CHECK")
    raw_area_rows = list(arcpy.da.SearchCursor(
        area_table, ["ISSUE", "STORED_RAW"]))
    assert any(issue == u"NON_NUMERIC_AREA" and raw == u"abc"
               for issue, raw in raw_area_rows)
    flow_table = os.path.join(result_gdb, "R10_FLOW_ALL_DATABASE")
    flow_area_total = sum(float(row[0] or 0.0)
                          for row in arcpy.da.SearchCursor(flow_table, ["AREA_M2"]))
    assert abs(flow_area_total - 280.0) < 0.001

    alias_tables = [name for name in required if not name.startswith(u"08_")]
    alias_tables.append("10_FLOW_SKIPPED_LAYERS")
    for name in alias_tables:
        path = os.path.join(result_gdb, u"R" + name)
        user_fields = [field.name for field in arcpy.ListFields(path)
                       if not common.is_system_field(field)]
        assert_chinese_aliases(path, user_fields)
    change_alias_fields = ["SRC_OID"] + list(change_module.RESULT_KEYS)
    for name in required:
        if name.startswith(u"08_"):
            path = os.path.join(result_gdb, u"R" + name)
            assert_chinese_aliases(path, change_alias_fields)

    values = {}
    cursor = arcpy.da.SearchCursor(ab_output, ["B_JOIN_ID", "IN_A_PCT"])
    try:
        for join_id, pct in cursor:
            values[int(join_id)] = float(pct)
    finally:
        del cursor
    assert abs(values[1] - 100.0) < 0.001
    assert abs(values[2] - 100.0) < 0.001
    assert abs(values[3] - 0.0) < 0.001
    assert_chinese_aliases(ab_output, ["B_JOIN_ID", "B_AREA_M2", "IN_A_M2", "IN_A_PCT"])

    a_values = dict((int(row[0]), float(row[1])) for row in arcpy.da.SearchCursor(
        ab_a_output, ["A_JOIN_ID", "B_COV_PCT"]))
    assert count(ab_a_output) == 2
    assert abs(a_values[1] - 90.0) < 0.001
    assert abs(a_values[2] - 100.0) < 0.001
    assert_chinese_aliases(
        ab_a_output, ["A_JOIN_ID", "A_AREA_M2", "B_COV_M2", "B_COV_PCT"])

    ratio_values = dict((int(row[0]), (float(row[1]), float(row[2])))
                        for row in arcpy.da.SearchCursor(
                            ratio_a_output, ["A_JOIN_ID", "B_COV_M2", "B_COV_PCT"]))
    assert count(ratio_a_output) == 3
    assert abs(ratio_values[1][0] - 100.0) < 0.001
    assert abs(ratio_values[1][1] - 100.0) < 0.001
    assert abs(ratio_values[2][0] - 50.0) < 0.001
    assert abs(ratio_values[2][1] - 50.0) < 0.001
    assert abs(ratio_values[3][0]) < 0.001
    assert abs(ratio_values[3][1]) < 0.001
    assert all(0.0 <= value[1] <= 100.0 for value in ratio_values.values())
    print("ALL_ARCGIS_PY27_SMOKE_TESTS_PASSED")
    print(temp_root)


if __name__ == "__main__":
    main()
