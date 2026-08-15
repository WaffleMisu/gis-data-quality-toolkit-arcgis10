# -*- coding: gbk -*-
u"""08 版本前后对比与占比。

对比变更前后两个面图层，通过完整的新旧相交关系和属性比较，输出新增、
灭失、属性变化、拆分合并四个结果图层。四层保留来源图层全部属性字段，
只追加检查结果字段；变化类型只使用上述四种词并支持英文分号组合。
"""
import os

import arcpy

import gis_check_common as common


GEOMETRY_CHANGE_TYPES = set([
    u"图形扩大", u"图形缩小", u"范围调整", u"整体移动",
    u"拆分", u"合并", u"重新组合",
])

CHANGE_TAG_ORDER = [u"新增", u"灭失", u"属性变化", u"拆分合并"]

RESULT_FIELD_SPECS = [
    ("CHG_TYPE", "TEXT", 100, u"变化类型"),
    ("CHG_DESC", "TEXT", 1000, u"变化说明"),
    ("CHG_GROUP", "TEXT", 30, u"变化组号"),
    ("CHG_FIELDS", "TEXT", 500, u"变化字段"),
    ("RECORD_M2", "DOUBLE", None, u"本记录面积平方米"),
    ("ADD_M2", "DOUBLE", None, u"新增范围面积平方米"),
    ("LOSS_M2", "DOUBLE", None, u"灭失范围面积平方米"),
    ("REL_OLD", "LONG", None, u"相关旧要素数"),
    ("REL_NEW", "LONG", None, u"相关新要素数"),
    ("OLD_OIDS", "TEXT", 500, u"关联旧要素OID"),
    ("OLD_IDS", "TEXT", 500, u"关联旧要素编号"),
    ("NEW_OIDS", "TEXT", 500, u"关联新要素OID"),
    ("NEW_IDS", "TEXT", 500, u"关联新要素编号"),
    ("FLAGS", "TEXT", 500, u"特殊标记"),
]
RESULT_KEYS = [spec[0] for spec in RESULT_FIELD_SPECS]


def parse_geometry_threshold(value):
    text = common.clean_text(value)
    if not text:
        return 99.99
    try:
        threshold = float(text)
    except Exception:
        raise ValueError(u"图形相似阈值必须是 0 至 100 之间的数字")
    if threshold < 0.0 or threshold > 100.0:
        raise ValueError(u"图形相似阈值必须在 0 至 100 之间")
    return threshold


def parse_min_overlap_area(value):
    text = common.clean_text(value)
    if not text:
        return 1.0
    try:
        result = float(text)
    except Exception:
        raise ValueError(u"最小有效相交面积必须是非负数字")
    if result < 0.0:
        raise ValueError(u"最小有效相交面积不能为负数")
    return result


def parse_compare_fields(value):
    text = common.clean_text(value)
    if not text:
        return []
    text = text.replace(u";", u",").replace(u"；", u",").replace(u"，", u",")
    return [common.clean_text(item) for item in text.split(u",") if common.clean_text(item)]


def safe_percent(part, total):
    return min(max(common.percent(part, total), 0.0), 100.0)


def cursor_dataset(path):
    """Return a Unicode path; ArcPy DA misreads GBK byte paths as UTF-8."""
    return common.clean_text(path)


def cursor_field_names(field_names):
    """Keep Python 2 ArcPy from re-decoding GBK dataset paths as UTF-8."""
    result = []
    for field_name in field_names:
        try:
            if isinstance(field_name, unicode):
                try:
                    field_name = str(field_name)
                except UnicodeEncodeError:
                    field_name = field_name.encode("gbk")
        except NameError:
            pass
        result.append(field_name)
    return result


def fmt_value(value):
    if value is None:
        return u""
    return common.clean_text(value)


def values_differ(left, right):
    left_text = common.clean_text(left)
    right_text = common.clean_text(right)
    if left_text == right_text:
        return False
    try:
        left_float = float(left_text)
        right_float = float(right_text)
        return abs(left_float - right_float) > 1e-9
    except Exception:
        return True


def ring_signed_area(ring):
    points = []
    for point in ring:
        if point is None:
            continue
        try:
            points.append((float(point.X), float(point.Y)))
        except Exception:
            continue
    count = len(points)
    if count < 3:
        return 0.0
    total = 0.0
    for index in range(count):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % count]
        total += x1 * y2 - x2 * y1
    return total / 2.0


def polygon_hole_count(geometry):
    try:
        part_count = int(geometry.partCount or 0)
    except Exception:
        return 0
    holes = 0
    for index in range(part_count):
        try:
            part = geometry.getPart(index)
        except Exception:
            continue
        ring_count = 0
        ring_has_points = False
        for point in part:
            if point is None:
                if ring_has_points:
                    ring_count += 1
                    ring_has_points = False
            else:
                ring_has_points = True
        if ring_has_points:
            ring_count += 1
        holes += max(0, ring_count - 1)
    return holes


def part_count(geometry):
    try:
        return int(geometry.partCount or 0)
    except Exception:
        return 0


def polygon_is_multipart(geometry):
    try:
        return bool(geometry.isMultipart)
    except Exception:
        try:
            return part_count(geometry) > 1
        except Exception:
            return False


def resolve_compare_fields(old_features, new_features, requested_names):
    old_map = common.field_map(old_features)
    new_map = common.field_map(new_features)
    old_keys = set(old_map.keys())
    new_keys = set(new_map.keys())

    if requested_names:
        wanted = []
        for name in requested_names:
            key = common.clean_text(name).upper()
            if key and key in old_map:
                wanted.append((key, old_map[key].name))
        missing_new = []
        for name in requested_names:
            key = common.clean_text(name).upper()
            if key and key in old_map and key not in new_map:
                missing_new.append(old_map[key].name)
    else:
        wanted = []
        for key in sorted(old_keys):
            field = old_map[key]
            if common.is_system_field(field):
                continue
            if common.clean_text(field.type).upper() == u"GLOBALID":
                continue
            wanted.append((key, field.name))
        missing_new = []

    compare_old_names = []
    compare_new_names = []
    type_mismatch = []
    for key, old_name in wanted:
        if key not in new_map:
            continue
        compare_old_names.append(old_name)
        compare_new_names.append(new_map[key].name)
        if common.field_type_key(old_map[key].type) != common.field_type_key(new_map[key].type):
            type_mismatch.append(old_name)
    return compare_old_names, compare_new_names, missing_new, type_mismatch


def build_side(source, gdb, name, prefix, id_field, field_names, canonical_names):
    common.require_polygon(source)
    specs = [(prefix + "_OID", "LONG"), (prefix + "_ID", "TEXT", 255),
             (prefix + "_AREA", "DOUBLE")]
    path = common.create_polygon_fc(gdb, name, arcpy.Describe(source).spatialReference, specs)
    search_fields = ["OID@", "SHAPE@", "SHAPE@AREA"]
    if id_field:
        search_fields.append(id_field.name)
    for field_name in field_names:
        search_fields.append(field_name)
    insert_fields = [prefix + "_OID", prefix + "_ID", prefix + "_AREA", "SHAPE@"]
    info = {}
    search = arcpy.da.SearchCursor(
        cursor_dataset(source), cursor_field_names(search_fields))
    insert = arcpy.da.InsertCursor(
        cursor_dataset(path), cursor_field_names(insert_fields))
    try:
        for row in search:
            source_oid = int(row[0])
            geometry = row[1]
            area_value = float(row[2] or 0.0)
            if common.geometry_is_empty(geometry):
                continue
            offset = 3
            id_value = None
            if id_field:
                id_value = row[offset]
                offset += 1
            values = {}
            for field_name, canonical_name in zip(field_names, canonical_names):
                values[canonical_name] = row[offset]
                offset += 1
            insert.insertRow((source_oid, common.clean_text(id_value), area_value, geometry))
            info[source_oid] = {
                "id": common.clean_text(id_value),
                "area": area_value,
                "part_count": part_count(geometry),
                "hole_count": polygon_hole_count(geometry),
                "multipart": polygon_is_multipart(geometry),
                "values": values,
            }
    finally:
        del search
        del insert
    return path, info


def copy_with_source_oid(source, gdb, name, oid_values=None):
    output_name = common.safe_name(name, gdb)
    output = os.path.join(gdb, output_name)
    common.delete_if_exists(output)
    src_oid_name = common.unique_field_name(source, u"SRC_OID")
    mappings = arcpy.FieldMappings()
    mappings.addTable(source)
    field_map = arcpy.FieldMap()
    field_map.addInputField(source, common.oid_field_name(source))
    output_field = field_map.outputField
    output_field.name = src_oid_name
    output_field.aliasName = common.field_alias(u"SRC_OID")
    output_field.type = "Long"
    output_field.precision = 10
    output_field.scale = 0
    field_map.outputField = output_field
    mappings.addFieldMap(field_map)
    where_clause = u""
    if oid_values is not None:
        where_clause = common.oid_where_clause(source, oid_values)
    arcpy.FeatureClassToFeatureClass_conversion(
        source, gdb, output_name, where_clause, mappings)
    return output, src_oid_name


def add_result_fields(fc):
    result = {}
    for requested, field_type, length, alias in RESULT_FIELD_SPECS:
        actual = common.unique_field_name(fc, requested)
        common.add_field(fc, actual, field_type, length, alias)
        result[requested] = actual
    return result


def join_change_tags(tags):
    return u";".join([tag for tag in CHANGE_TAG_ORDER if tag in tags])


def unique_text(values):
    result = []
    for value in values:
        text = common.clean_text(value)
        if text and text not in result:
            result.append(text)
    return result


def oid_text(values):
    return u",".join([u"%d" % int(value) for value in sorted(set(values))])


def id_text(info, oid_values):
    return u",".join(unique_text([info[oid]["id"] for oid in sorted(set(oid_values))]))


def relation_description(n_old, n_new):
    if n_old == 1 and n_new > 1:
        return u"由1个旧要素拆分为%s个新要素" % n_new
    if n_old > 1 and n_new == 1:
        return u"由%s个旧要素合并为1个新要素" % n_old
    if n_old > 1 and n_new > 1:
        return u"由%s个旧要素拆分合并为%s个新要素" % (n_old, n_new)
    return u""


def compose_description(record_type, record_area, relation_text, field_details,
                        add_area, loss_area):
    parts = []
    if record_type == u"新增":
        parts.append(u"新增范围%.2f平方米" % record_area)
    elif record_type == u"灭失":
        parts.append(u"灭失范围%.2f平方米" % record_area)
    elif record_type == u"属性变化":
        parts.append(u"属性发生变化")
    if relation_text:
        parts.append(relation_text)
    parts.extend(unique_text(field_details))
    if record_type != u"新增" and add_area >= 0.01:
        parts.append(u"新增范围共%.2f平方米" % add_area)
    if record_type != u"灭失" and loss_area >= 0.01:
        parts.append(u"灭失范围共%.2f平方米" % loss_area)
    return (u"；".join(parts) + u"；") if parts else u""


def fill_result_layer(output, source_oid_field, result_fields, payload_builder):
    field_names = [source_oid_field, "SHAPE@AREA"] + [
        result_fields[key] for key in RESULT_KEYS]
    cursor = arcpy.da.UpdateCursor(
        cursor_dataset(output), cursor_field_names(field_names))
    try:
        for row in cursor:
            if row[0] is None:
                continue
            source_oid = int(row[0])
            record_area = float(row[1] or 0.0)
            payload = payload_builder(source_oid, record_area)
            for index, key in enumerate(RESULT_KEYS):
                row[2 + index] = payload.get(key)
            cursor.updateRow(row)
    finally:
        del cursor


def final_change_type(geom_typ, attr_chg):
    if geom_typ == u"新增":
        return u"新增要素"
    if geom_typ == u"减少":
        return u"减少要素"
    if geom_typ == u"未变化":
        return u"仅属性变化" if attr_chg else u"未变化"
    if geom_typ in GEOMETRY_CHANGE_TYPES:
        return u"图形与属性同时变化" if attr_chg else geom_typ
    return geom_typ


def build_desc(geom_typ, change_typ, n_new, n_old, field_details, add_area, remove_area):
    parts = []
    if geom_typ == u"拆分":
        parts.append(u"拆分为%s个新要素" % n_new)
    elif geom_typ == u"合并":
        parts.append(u"合并自%s个旧要素" % n_old)
    elif geom_typ == u"重新组合":
        parts.append(u"重新组合（%s个旧要素→%s个新要素）" % (n_old, n_new))
    elif geom_typ == u"新增":
        parts.append(u"新增要素")
    elif geom_typ == u"整体移动":
        parts.append(u"整体移动（编号相同，位置发生变化）")
    elif geom_typ == u"疑似错误匹配":
        parts.append(u"仅与旧要素有极小碎片相交，疑似错误匹配")
    else:
        parts.append(change_typ)
    for detail in field_details:
        parts.append(detail)
    if add_area >= 0.01:
        parts.append(u"新增范围%.2f平方米" % add_area)
    if remove_area >= 0.01:
        parts.append(u"减少范围%.2f平方米" % remove_area)
    if not parts:
        return u""
    return u"；".join(parts) + u"；"


def build_result(geom_typ, change_typ, attr_chg, field_details, chg_desc,
                 add_m2, remove_m2, cover_m2, match_m2, new_in_old, old_in_new,
                 rel_new, rel_old, rel_oids, rel_ids, flags):
    return {
        "change_typ": change_typ,
        "geom_typ": geom_typ,
        "attr_chg": u"是" if attr_chg else u"否",
        "field_chg": u",".join([detail.split(u"：")[0] for detail in field_details]),
        "field_details": list(field_details),
        "chg_desc": chg_desc,
        "add_m2": add_m2,
        "remove_m2": remove_m2,
        "cover_m2": cover_m2,
        "match_m2": match_m2,
        "new_in_old": new_in_old,
        "old_in_new": old_in_new,
        "rel_new": rel_new,
        "rel_old": rel_old,
        "rel_oids": rel_oids,
        "rel_ids": rel_ids,
        "flags": u";".join(flags),
    }


def main():
    old_features = arcpy.GetParameterAsText(0)
    new_features = arcpy.GetParameterAsText(1)
    old_id_name = common.clean_text(arcpy.GetParameterAsText(2))
    new_id_name = common.clean_text(arcpy.GetParameterAsText(3))
    compare_text = arcpy.GetParameterAsText(4)
    geometry_threshold = parse_geometry_threshold(arcpy.GetParameterAsText(5))
    min_overlap_area = parse_min_overlap_area(arcpy.GetParameterAsText(6))
    output_location = arcpy.GetParameterAsText(7)

    use_ids = bool(old_id_name and new_id_name)
    if bool(old_id_name) != bool(new_id_name):
        raise ValueError(u"旧标识字段和新标识字段必须同时填写或同时留空")

    common.require_polygon(old_features)
    common.require_polygon(new_features)
    common.warn_if_area_not_metres(old_features)
    common.warn_if_area_not_metres(new_features)
    old_sr = arcpy.Describe(old_features).spatialReference
    new_sr = arcpy.Describe(new_features).spatialReference
    if getattr(old_sr, "factoryCode", 0) != getattr(new_sr, "factoryCode", 0):
        common.warning(u"新旧图层坐标系代码不同，建议先统一投影后再正式统计。")

    old_id_field = common.find_field(old_features, old_id_name) if old_id_name else None
    new_id_field = common.find_field(new_features, new_id_name) if new_id_name else None
    if old_id_name and old_id_field is None:
        raise ValueError(u"变更前图层缺少标识字段 %s" % old_id_name)
    if new_id_name and new_id_field is None:
        raise ValueError(u"变更后图层缺少标识字段 %s" % new_id_name)

    requested_names = parse_compare_fields(compare_text)
    compare_old_names, compare_new_names, missing_new_fields, type_mismatch_fields = (
        resolve_compare_fields(old_features, new_features, requested_names))
    if missing_new_fields:
        common.warning(u"以下字段在变更前存在但变更后缺失：%s" % u",".join(missing_new_fields))
    if type_mismatch_fields:
        common.warning(u"以下字段新旧类型不一致：%s" % u",".join(type_mismatch_fields))
    if requested_names and not compare_old_names:
        common.warning(u"没有可比较的同名字段，本次仅做图形变化判断。")

    gdb = common.ensure_result_gdb(output_location, old_features, new_features)
    temporary = []

    old_copy, old_info = build_side(
        old_features, gdb, u"TMP08_OLD_%s" % common.timestamp(), u"OLD",
        old_id_field, compare_old_names, compare_old_names)
    new_copy, new_info = build_side(
        new_features, gdb, u"TMP08_NEW_%s" % common.timestamp(), u"NEW",
        new_id_field, compare_new_names, compare_old_names)
    temporary.extend([old_copy, new_copy])

    try:
        if not old_info or not new_info:
            raise ValueError(u"变更前或变更后图层没有有效要素，请检查输入数据。")

        pair_areas = {}
        pair_intersection = common.temp_path(gdb, "TMP08_PAIR_INTERSECT")
        temporary.append(pair_intersection)
        arcpy.Intersect_analysis([new_copy, old_copy], pair_intersection, "ALL", "", "INPUT")
        cursor = arcpy.da.SearchCursor(
            cursor_dataset(pair_intersection),
            cursor_field_names(["NEW_OID", "OLD_OID", "SHAPE@AREA"]))
        try:
            for new_oid, old_oid, area_value in cursor:
                if new_oid is None or old_oid is None:
                    continue
                key = (int(new_oid), int(old_oid))
                pair_areas[key] = pair_areas.get(key, 0.0) + float(area_value or 0.0)
        finally:
            del cursor

        old_dissolved = common.temp_path(gdb, "TMP08_OLD_DISSOLVE")
        new_dissolved = common.temp_path(gdb, "TMP08_NEW_DISSOLVE")
        temporary.extend([old_dissolved, new_dissolved])
        arcpy.Dissolve_management(old_copy, old_dissolved)
        arcpy.Dissolve_management(new_copy, new_dissolved)

        cover_areas = {}
        new_cover_intersect = common.temp_path(gdb, "TMP08_NEW_COVER")
        temporary.append(new_cover_intersect)
        arcpy.Intersect_analysis([new_copy, old_dissolved], new_cover_intersect, "ALL", "", "INPUT")
        cursor = arcpy.da.SearchCursor(
            cursor_dataset(new_cover_intersect),
            cursor_field_names(["NEW_OID", "SHAPE@AREA"]))
        try:
            for new_oid, area_value in cursor:
                if new_oid is not None:
                    key = int(new_oid)
                    cover_areas[key] = cover_areas.get(key, 0.0) + float(area_value or 0.0)
        finally:
            del cursor

        old_cover_areas = {}
        old_cover_intersect = common.temp_path(gdb, "TMP08_OLD_COVER")
        temporary.append(old_cover_intersect)
        arcpy.Intersect_analysis([old_copy, new_dissolved], old_cover_intersect, "ALL", "", "INPUT")
        cursor = arcpy.da.SearchCursor(
            cursor_dataset(old_cover_intersect),
            cursor_field_names(["OLD_OID", "SHAPE@AREA"]))
        try:
            for old_oid, area_value in cursor:
                if old_oid is not None:
                    key = int(old_oid)
                    old_cover_areas[key] = old_cover_areas.get(key, 0.0) + float(area_value or 0.0)
        finally:
            del cursor

        new_to_olds = {}
        old_to_news = {}
        new_any_overlap = set()
        old_any_overlap = set()
        for (new_oid, old_oid), area_value in pair_areas.items():
            if area_value > 0.0:
                new_any_overlap.add(new_oid)
                old_any_overlap.add(old_oid)
            if area_value > 0.0 and area_value >= min_overlap_area:
                new_to_olds.setdefault(new_oid, []).append((old_oid, area_value))
                old_to_news.setdefault(old_oid, []).append((new_oid, area_value))
        for new_oid in new_to_olds:
            new_to_olds[new_oid].sort(key=lambda item: (-item[1], item[0]))
        for old_oid in old_to_news:
            old_to_news[old_oid].sort(key=lambda item: (-item[1], item[0]))

        parent = {}

        def find(node):
            root = node
            while parent.get(root, root) != root:
                root = parent[root]
            while parent.get(node, node) != node:
                next_node = parent[node]
                parent[node] = root
                node = next_node
            return root

        def union(left, right):
            root_left = find(left)
            root_right = find(right)
            if root_left != root_right:
                parent[root_right] = root_left

        for (new_oid, old_oid), area_value in pair_areas.items():
            if area_value > 0.0 and area_value >= min_overlap_area:
                union(u"N:%d" % new_oid, u"O:%d" % old_oid)

        comp_new = {}
        comp_old = {}
        for new_oid in new_info:
            root = find(u"N:%d" % new_oid)
            comp_new.setdefault(root, set()).add(new_oid)
        for old_oid in old_info:
            root = find(u"O:%d" % old_oid)
            comp_old.setdefault(root, set()).add(old_oid)

        old_by_id = {}
        new_by_id = {}
        for old_oid, item in old_info.items():
            if item["id"]:
                old_by_id.setdefault(item["id"], []).append(old_oid)
        for new_oid, item in new_info.items():
            if item["id"]:
                new_by_id.setdefault(item["id"], []).append(new_oid)
        duplicate_old_ids = [key for key, values in old_by_id.items() if len(values) > 1]
        duplicate_new_ids = [key for key, values in new_by_id.items() if len(values) > 1]
        if duplicate_old_ids:
            common.warning(u"变更前有 %s 个重复标识" % len(duplicate_old_ids))
        if duplicate_new_ids:
            common.warning(u"变更后有 %s 个重复标识" % len(duplicate_new_ids))
        new_id_set = set(new_by_id.keys())

        new_result = {}
        for new_oid in new_info:
            item = new_info[new_oid]
            root = find(u"N:%d" % new_oid)
            n_new = len(comp_new.get(root, set()))
            n_old = len(comp_old.get(root, set()))
            matched = new_to_olds.get(new_oid, [])
            matched_olds = [pair[0] for pair in matched]
            cover_area = min(cover_areas.get(new_oid, 0.0), item["area"]) if item["area"] > 0 else 0.0
            new_area = item["area"]
            add_area = max(0.0, new_area - cover_area)

            primary_old_oid = matched[0][0] if matched else None
            primary_old = old_info.get(primary_old_oid) if primary_old_oid is not None else None
            primary_overlap = matched[0][1] if matched else 0.0

            if n_old == 0:
                if use_ids and item["id"] and item["id"] in old_by_id:
                    geom_typ = u"整体移动"
                elif new_oid in new_any_overlap:
                    geom_typ = u"疑似错误匹配"
                else:
                    geom_typ = u"新增"
            elif n_old == 1 and n_new == 1:
                old_item = old_info[primary_old_oid]
                new_in_old = safe_percent(primary_overlap, new_area)
                old_in_new = safe_percent(primary_overlap, old_item["area"])
                if new_in_old >= geometry_threshold and old_in_new >= geometry_threshold:
                    geom_typ = u"未变化"
                elif new_in_old >= geometry_threshold:
                    geom_typ = u"图形缩小"
                elif old_in_new >= geometry_threshold:
                    geom_typ = u"图形扩大"
                else:
                    geom_typ = u"范围调整"
            elif n_old == 1 and n_new > 1:
                geom_typ = u"拆分"
            elif n_old > 1 and n_new == 1:
                geom_typ = u"合并"
            else:
                geom_typ = u"重新组合"

            field_details = []
            attr_chg = False
            if matched:
                for canonical_name in compare_old_names:
                    new_value = item["values"].get(canonical_name)
                    old_values = []
                    for matched_old_oid, unused_area in matched:
                        old_value = old_info[matched_old_oid]["values"].get(canonical_name)
                        if not any(not values_differ(old_value, saved) for saved in old_values):
                            old_values.append(old_value)
                    if any(values_differ(old_value, new_value) for old_value in old_values):
                        attr_chg = True
                        field_details.append(
                            u"%s：%s→%s" % (
                                canonical_name,
                                u"/".join([fmt_value(value) for value in old_values]),
                                fmt_value(new_value)))

            change_typ = final_change_type(geom_typ, attr_chg)

            flags = []
            if use_ids:
                if not item["id"]:
                    flags.append(u"编号为空")
                elif len(new_by_id.get(item["id"], [])) > 1:
                    flags.append(u"编号重复")
                if (primary_old is not None and item["id"] and primary_old["id"]
                        and item["id"] != primary_old["id"]):
                    flags.append(u"编号变化")
                if geom_typ == u"整体移动":
                    flags.append(u"同编号位置完全不同")
            if type_mismatch_fields:
                flags.append(u"字段类型不一致：" + u",".join(type_mismatch_fields))
            if missing_new_fields:
                flags.append(u"字段缺失：" + u",".join(missing_new_fields))
            if primary_old is not None:
                if item["hole_count"] > primary_old["hole_count"]:
                    flags.append(u"新增空洞")
                elif item["hole_count"] < primary_old["hole_count"]:
                    flags.append(u"消除空洞")
                if item["multipart"] and not primary_old["multipart"]:
                    flags.append(u"单部件变多部件")
                elif not item["multipart"] and primary_old["multipart"]:
                    flags.append(u"多部件变单部件")
            if geom_typ == u"疑似错误匹配":
                flags.append(u"疑似错误匹配（极小碎片相交）")

            remove_area = 0.0
            if n_old == 1 and n_new == 1 and primary_old is not None:
                remove_area = max(0.0, primary_old["area"] - primary_overlap)

            old_oids_text = u",".join([u"%d" % oid for oid in matched_olds])
            old_ids_text = u",".join(
                [old_info[oid]["id"] for oid in matched_olds if old_info[oid]["id"]])

            desc = build_desc(geom_typ, change_typ, n_new, n_old, field_details,
                              add_area, remove_area)

            new_result[new_oid] = build_result(
                geom_typ, change_typ, attr_chg, field_details, desc,
                add_area, remove_area, cover_area, primary_overlap,
                safe_percent(primary_overlap, new_area),
                safe_percent(primary_overlap, primary_old["area"]) if primary_old else 0.0,
                n_new, n_old, old_oids_text, old_ids_text, flags)

        old_result = {}
        for old_oid in old_info:
            item = old_info[old_oid]
            root = find(u"O:%d" % old_oid)
            n_new = len(comp_new.get(root, set()))
            n_old = len(comp_old.get(root, set()))
            matched = old_to_news.get(old_oid, [])
            matched_news = [pair[0] for pair in matched]
            cover_area = min(old_cover_areas.get(old_oid, 0.0), item["area"]) if item["area"] > 0 else 0.0
            remove_area = max(0.0, item["area"] - cover_area)

            primary_new_oid = matched[0][0] if matched else None
            primary_new = new_info.get(primary_new_oid) if primary_new_oid is not None else None
            primary_overlap = matched[0][1] if matched else 0.0

            if n_new == 0:
                if use_ids and item["id"] and item["id"] in new_id_set:
                    geom_typ = u"整体移动"
                elif old_oid in old_any_overlap:
                    geom_typ = u"疑似错误匹配"
                else:
                    geom_typ = u"减少"
            elif n_new == 1 and n_old == 1:
                geom_typ = new_result[matched_news[0]]["geom_typ"]
            elif n_new > 1 and n_old == 1:
                geom_typ = u"拆分"
            elif n_new == 1 and n_old > 1:
                geom_typ = u"合并"
            else:
                geom_typ = u"重新组合"

            field_details = []
            attr_chg = False
            if primary_new is not None:
                for canonical_name in compare_old_names:
                    old_value = item["values"].get(canonical_name)
                    new_value = primary_new["values"].get(canonical_name)
                    if values_differ(old_value, new_value):
                        attr_chg = True
                        field_details.append(
                            u"%s：%s→%s" % (canonical_name, fmt_value(old_value), fmt_value(new_value)))

            change_typ = final_change_type(geom_typ, attr_chg)

            flags = []
            if use_ids:
                if not item["id"]:
                    flags.append(u"编号为空")
                elif len(old_by_id.get(item["id"], [])) > 1:
                    flags.append(u"编号重复")
                if (primary_new is not None and item["id"] and primary_new["id"]
                        and item["id"] != primary_new["id"]):
                    flags.append(u"编号变化")
                if geom_typ == u"整体移动":
                    flags.append(u"同编号位置完全不同")
            if type_mismatch_fields:
                flags.append(u"字段类型不一致：" + u",".join(type_mismatch_fields))
            if missing_new_fields:
                flags.append(u"字段缺失：" + u",".join(missing_new_fields))
            if primary_new is not None:
                if item["hole_count"] > primary_new["hole_count"]:
                    flags.append(u"消除空洞")
                elif item["hole_count"] < primary_new["hole_count"]:
                    flags.append(u"新增空洞")
                if item["multipart"] and not primary_new["multipart"]:
                    flags.append(u"多部件变单部件")
                elif not item["multipart"] and primary_new["multipart"]:
                    flags.append(u"单部件变多部件")
            if geom_typ == u"疑似错误匹配":
                flags.append(u"疑似错误匹配（极小碎片相交）")

            add_area = 0.0
            if n_new == 1 and n_old == 1 and primary_new is not None:
                add_area = max(0.0, primary_new["area"] - primary_overlap)

            new_oids_text = u",".join([u"%d" % oid for oid in matched_news])
            new_ids_text = u",".join(
                [new_info[oid]["id"] for oid in matched_news if new_info[oid]["id"]])

            desc = build_desc(geom_typ, change_typ, n_new, n_old, field_details,
                              add_area, remove_area)

            old_result[old_oid] = build_result(
                geom_typ, change_typ, attr_chg, field_details, desc,
                add_area, remove_area, cover_area, primary_overlap,
                safe_percent(primary_overlap, primary_new["area"]) if primary_new else 0.0,
                safe_percent(primary_overlap, item["area"]),
                n_new, n_old, new_oids_text, new_ids_text, flags)

        all_roots = set(comp_new.keys()) | set(comp_old.keys())

        def component_sort_key(root):
            old_values = sorted(comp_old.get(root, set()))
            new_values = sorted(comp_new.get(root, set()))
            return (old_values[0] if old_values else 2147483647,
                    new_values[0] if new_values else 2147483647)

        group_ids = {}
        for index, root in enumerate(sorted(all_roots, key=component_sort_key)):
            group_ids[root] = u"G%06d" % (index + 1)

        group_add = {}
        group_loss = {}
        group_details = {}
        group_flags = {}
        for root in all_roots:
            new_oids = comp_new.get(root, set())
            old_oids = comp_old.get(root, set())
            group_add[root] = sum(new_result[oid]["add_m2"] for oid in new_oids)
            group_loss[root] = sum(old_result[oid]["remove_m2"] for oid in old_oids)
            group_details[root] = unique_text([
                detail for oid in new_oids
                for detail in new_result[oid].get("field_details", [])])
            flags = []
            for oid in new_oids:
                flags.extend(new_result[oid]["flags"].split(u";") if new_result[oid]["flags"] else [])
            for oid in old_oids:
                flags.extend(old_result[oid]["flags"].split(u";") if old_result[oid]["flags"] else [])
            group_flags[root] = u";".join(unique_text(flags))

        def root_for_new(new_oid):
            return find(u"N:%d" % new_oid)

        def root_for_old(old_oid):
            return find(u"O:%d" % old_oid)

        def is_split_merge(root):
            return (len(comp_old.get(root, set())) > 0
                    and len(comp_new.get(root, set())) > 0
                    and (len(comp_old.get(root, set())) != 1
                         or len(comp_new.get(root, set())) != 1))

        def new_tags(new_oid):
            root = root_for_new(new_oid)
            result = new_result[new_oid]
            tags = set()
            if result["add_m2"] >= 0.01 or result["geom_typ"] == u"新增":
                tags.add(u"新增")
            if group_loss[root] >= 0.01:
                tags.add(u"灭失")
            if result["attr_chg"] == u"是":
                tags.add(u"属性变化")
            if is_split_merge(root):
                tags.add(u"拆分合并")
            return tags

        def fields_from_details(details):
            return u",".join(unique_text([
                detail.split(u"：", 1)[0] for detail in details if u"：" in detail]))

        def base_payload(root, tags, description, details, record_area,
                         add_area, loss_area, flags):
            old_oids = sorted(comp_old.get(root, set()))
            new_oids = sorted(comp_new.get(root, set()))
            return {
                "CHG_TYPE": join_change_tags(tags),
                "CHG_DESC": description,
                "CHG_GROUP": group_ids[root],
                "CHG_FIELDS": fields_from_details(details),
                "RECORD_M2": record_area,
                "ADD_M2": add_area,
                "LOSS_M2": loss_area,
                "REL_OLD": len(old_oids),
                "REL_NEW": len(new_oids),
                "OLD_OIDS": oid_text(old_oids),
                "OLD_IDS": id_text(old_info, old_oids),
                "NEW_OIDS": oid_text(new_oids),
                "NEW_IDS": id_text(new_info, new_oids),
                "FLAGS": flags,
            }

        def new_payload(new_oid, record_area, record_type):
            root = root_for_new(new_oid)
            result = new_result[new_oid]
            details = result.get("field_details", [])
            tags = new_tags(new_oid)
            tags.add(record_type)
            relation_text = relation_description(
                len(comp_old.get(root, set())), len(comp_new.get(root, set())))
            add_area = record_area if record_type == u"新增" else result["add_m2"]
            loss_area = group_loss[root]
            description = compose_description(
                record_type, record_area, relation_text, details, add_area, loss_area)
            return base_payload(
                root, tags, description, details, record_area, add_area, loss_area,
                result["flags"])

        def old_loss_payload(old_oid, record_area):
            root = root_for_old(old_oid)
            tags = set([u"灭失"])
            if group_add[root] >= 0.01:
                tags.add(u"新增")
            if group_details[root]:
                tags.add(u"属性变化")
            if is_split_merge(root):
                tags.add(u"拆分合并")
            relation_text = relation_description(
                len(comp_old.get(root, set())), len(comp_new.get(root, set())))
            description = compose_description(
                u"灭失", record_area, relation_text, group_details[root],
                group_add[root], record_area)
            return base_payload(
                root, tags, description, group_details[root], record_area,
                group_add[root], record_area, group_flags[root])

        old_base = common.dataset_name(old_features)
        new_base = common.dataset_name(new_features)
        legacy_names = [
            u"08_变更后对比结果_%s" % new_base,
            u"08_变更前对比结果_%s" % old_base,
            u"08_增减范围_%s" % new_base,
            u"08_新旧关系明细", u"08_变化汇总",
        ]
        for name in legacy_names:
            common.delete_if_exists(common.output_path(gdb, name))
        old_report = common.report_file(output_location, u"08_变更前后对比汇总.txt")
        if os.path.isfile(old_report):
            try:
                os.remove(old_report)
            except OSError:
                common.warning(u"旧版汇总TXT正在使用或无法删除，不影响本次四图层结果。")

        full_new, full_new_src = copy_with_source_oid(
            new_features, gdb, u"TMP08_FULL_NEW_%s" % common.timestamp())
        full_old, full_old_src = copy_with_source_oid(
            old_features, gdb, u"TMP08_FULL_OLD_%s" % common.timestamp())
        temporary.extend([full_new, full_old])

        added_output = common.output_path(gdb, u"08_新增_%s" % new_base)
        loss_output = common.output_path(gdb, u"08_灭失_%s" % old_base)
        common.delete_if_exists(added_output)
        common.delete_if_exists(loss_output)
        arcpy.Erase_analysis(full_new, old_dissolved, added_output)
        arcpy.Erase_analysis(full_old, new_dissolved, loss_output)

        added_src_field = common.find_field(added_output, full_new_src).name
        loss_src_field = common.find_field(loss_output, full_old_src).name
        added_fields = add_result_fields(added_output)
        loss_fields = add_result_fields(loss_output)
        fill_result_layer(
            added_output, added_src_field, added_fields,
            lambda oid, area: new_payload(oid, area, u"新增"))
        fill_result_layer(
            loss_output, loss_src_field, loss_fields, old_loss_payload)

        attribute_oids = sorted([
            oid for oid in new_result if new_result[oid]["attr_chg"] == u"是"])
        split_merge_oids = sorted([
            oid for oid in new_result if is_split_merge(root_for_new(oid))])
        attribute_output, attribute_src = copy_with_source_oid(
            new_features, gdb, u"08_属性变化_%s" % new_base, attribute_oids)
        split_merge_output, split_merge_src = copy_with_source_oid(
            new_features, gdb, u"08_拆分合并_%s" % new_base, split_merge_oids)
        attribute_fields = add_result_fields(attribute_output)
        split_merge_fields = add_result_fields(split_merge_output)
        fill_result_layer(
            attribute_output, attribute_src, attribute_fields,
            lambda oid, area: new_payload(oid, area, u"属性变化"))
        fill_result_layer(
            split_merge_output, split_merge_src, split_merge_fields,
            lambda oid, area: new_payload(oid, area, u"拆分合并"))

        common.message(u"新增图层：%s（%s条）" % (
            added_output, arcpy.GetCount_management(added_output).getOutput(0)))
        common.message(u"灭失图层：%s（%s条）" % (
            loss_output, arcpy.GetCount_management(loss_output).getOutput(0)))
        common.message(u"属性变化图层：%s（%s条）" % (
            attribute_output, arcpy.GetCount_management(attribute_output).getOutput(0)))
        common.message(u"拆分合并图层：%s（%s条）" % (
            split_merge_output, arcpy.GetCount_management(split_merge_output).getOutput(0)))
    finally:
        for item in reversed(temporary):
            common.delete_if_exists(item)


if __name__ == "__main__":
    common.execute_tool(main)
