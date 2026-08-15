# -*- coding: gbk -*-
"""Geometry-location helpers compatible with ArcGIS Desktop Python 2.7."""

import math


MAX_GRID_ASSIGNMENTS = 200000
MAX_CANDIDATE_PAIRS = 250000
MAX_LOCATIONS = 500
EPSILON = 1.0e-12


PROBLEM_RULES = [
    ((u"null geometry", u"null_geometry", u"empty geometry"),
     u"空几何", u"检查数据来源，补绘缺失图形或删除确认无效的空记录。"),
    ((u"self intersection", u"self_intersection"),
     u"自相交", u"在错误点附近检查交叉边，按正确边界重绘后重新检查几何。"),
    ((u"duplicate vertex", u"duplicate_vertex"),
     u"重复顶点", u"删除重复顶点，确认相邻边界形状不发生非预期变化。"),
    ((u"short segment", u"short_segment"),
     u"短线段", u"放大检查候选短边，合并无意义节点或按正确边界重绘。"),
    ((u"unclosed ring", u"unclosed_ring"),
     u"环未闭合", u"检查环的首尾节点并闭合边界。"),
    ((u"incorrect ring ordering", u"incorrect_ring_ordering"),
     u"环方向错误", u"检查外环和内环方向及孔洞关系，按正确拓扑重建图形。"),
    ((u"incorrect segment orientation", u"incorrect_segment_orientation"),
     u"线段方向错误", u"检查曲线或复合线段方向，必要时按正确顺序重建边界。"),
    ((u"empty part", u"empty_part"),
     u"空部件", u"检查多部件结构，删除空部件或重新构造有效部件。"),
    ((u"discontinuous part", u"discontinuous_part"),
     u"部件不连续", u"检查部件连接处，修正断点或拆分为正确的多部件图形。"),
    ((u"mismatched attribute", u"mismatched_attribute"),
     u"几何属性不一致", u"重建几何并重新计算几何属性后复查。"),
]


def clean_problem_key(value):
    if value is None:
        text = u""
    elif isinstance(value, unicode):
        text = value
    elif isinstance(value, str):
        for encoding in ("gbk", "utf-8", "mbcs"):
            try:
                text = value.decode(encoding)
                break
            except Exception:
                text = None
        if text is None:
            text = value.decode("gbk", "replace")
    else:
        text = unicode(value)
    return text.strip().lower().replace(u"-", u"_")


def problem_info(problem_code):
    key = clean_problem_key(problem_code)
    for patterns, name, advice in PROBLEM_RULES:
        for pattern in patterns:
            if pattern in key:
                return name, advice
    return u"未识别几何问题", u"保留原始问题代码，定位源要素后结合 ArcGIS 检查结果人工复核。"


def sharp_angle_info():
    return u"尖锐角", u"放大检查该顶点；确认不是合理边界后，调整或删除造成尖角的节点。"


def point_xy(point):
    return float(point.X), float(point.Y)


def distance(left, right):
    return math.hypot(right[0] - left[0], right[1] - left[1])


def same_point(left, right, tolerance=EPSILON):
    return distance(left, right) <= max(float(tolerance or 0.0), EPSILON)


def signed_area(points):
    if len(points) < 3:
        return 0.0
    total = 0.0
    for index, point in enumerate(points):
        next_point = points[(index + 1) % len(points)]
        total += point[0] * next_point[1] - next_point[0] * point[1]
    return total / 2.0


def _append_ring(rings, raw_points, part_no, ring_no, tolerance):
    if not raw_points:
        return
    closed = len(raw_points) > 1 and same_point(raw_points[0], raw_points[-1], tolerance)
    points = list(raw_points[:-1] if closed else raw_points)
    rings.append({
        "part_no": part_no,
        "ring_no": ring_no,
        "is_hole": ring_no > 1,
        "closed": closed,
        "points": points,
    })


def extract_rings(geometry, tolerance=EPSILON):
    rings = []
    if geometry is None:
        return rings
    for part_index in range(int(getattr(geometry, "partCount", 0) or 0)):
        part = geometry.getPart(part_index)
        raw_points = []
        ring_no = 1
        for point in part:
            if point is None:
                _append_ring(rings, raw_points, part_index + 1, ring_no, tolerance)
                raw_points = []
                ring_no += 1
            else:
                raw_points.append(point_xy(point))
        _append_ring(rings, raw_points, part_index + 1, ring_no, tolerance)
    return rings


def ring_segments(ring):
    points = ring["points"]
    if len(points) < 2:
        return []
    count = len(points) if ring["closed"] else len(points) - 1
    segments = []
    for index in range(count):
        segments.append({
            "part_no": ring["part_no"],
            "ring_no": ring["ring_no"],
            "item_no": index + 1,
            "ring_segment_count": count,
            "closed": ring["closed"],
            "start": points[index],
            "end": points[(index + 1) % len(points)],
        })
    return segments


def geometry_segments(geometry, tolerance=EPSILON):
    segments = []
    for ring in extract_rings(geometry, tolerance):
        segments.extend(ring_segments(ring))
    return segments


def make_location(x, y, precision, part_no=0, ring_no=0, item_no=0,
                  related_no=0, angle=None, detail=u""):
    return {
        "x": float(x), "y": float(y), "precision": precision,
        "part_no": int(part_no or 0), "ring_no": int(ring_no or 0),
        "item_no": int(item_no or 0), "related_no": int(related_no or 0),
        "angle": angle, "detail": detail,
    }


def find_duplicate_vertices(geometry, tolerance=EPSILON):
    locations = []
    for ring in extract_rings(geometry, tolerance):
        seen = {}
        for index, point in enumerate(ring["points"]):
            key = (round(point[0], 12), round(point[1], 12))
            if key in seen:
                locations.append(make_location(
                    point[0], point[1], u"精确", ring["part_no"], ring["ring_no"],
                    index + 1, seen[key] + 1, detail=u"两个顶点坐标完全相同"))
                if len(locations) >= MAX_LOCATIONS:
                    return locations
            else:
                seen[key] = index
    return locations


def find_short_segments(geometry, tolerance=EPSILON):
    locations = []
    limit = max(float(tolerance or 0.0), EPSILON)
    for segment in geometry_segments(geometry, tolerance):
        length = distance(segment["start"], segment["end"])
        if length > limit:
            continue
        x_value = (segment["start"][0] + segment["end"][0]) / 2.0
        y_value = (segment["start"][1] + segment["end"][1]) / 2.0
        precision = u"精确" if length <= EPSILON else u"候选"
        locations.append(make_location(
            x_value, y_value, precision, segment["part_no"], segment["ring_no"],
            segment["item_no"], detail=u"线段长度 %.12g" % length))
        if len(locations) >= MAX_LOCATIONS:
            break
    return locations


def find_unclosed_rings(geometry, tolerance=EPSILON):
    locations = []
    for ring in extract_rings(geometry, tolerance):
        points = ring["points"]
        if ring["closed"] or not points:
            continue
        for item_no, point in ((1, points[0]), (len(points), points[-1])):
            locations.append(make_location(
                point[0], point[1], u"候选", ring["part_no"], ring["ring_no"],
                item_no, detail=u"未闭合环的首尾候选点"))
    return locations[:MAX_LOCATIONS]


def _segment_bbox(segment):
    return (min(segment["start"][0], segment["end"][0]),
            min(segment["start"][1], segment["end"][1]),
            max(segment["start"][0], segment["end"][0]),
            max(segment["start"][1], segment["end"][1]))


def _candidate_pairs(segments):
    if len(segments) < 2:
        return [], u""
    boxes = [_segment_bbox(segment) for segment in segments]
    min_x = min([box[0] for box in boxes])
    min_y = min([box[1] for box in boxes])
    max_x = max([box[2] for box in boxes])
    max_y = max([box[3] for box in boxes])
    divisions = max(1, int(math.sqrt(len(segments))))
    cell_width = (max_x - min_x) / float(divisions) or 1.0
    cell_height = (max_y - min_y) / float(divisions) or 1.0
    cells = {}
    assignments = 0
    for index, box in enumerate(boxes):
        x1 = int(math.floor((box[0] - min_x) / cell_width))
        x2 = int(math.floor((box[2] - min_x) / cell_width))
        y1 = int(math.floor((box[1] - min_y) / cell_height))
        y2 = int(math.floor((box[3] - min_y) / cell_height))
        x1, x2 = max(0, x1), min(divisions, x2)
        y1, y2 = max(0, y1), min(divisions, y2)
        for cell_x in range(x1, x2 + 1):
            for cell_y in range(y1, y2 + 1):
                cells.setdefault((cell_x, cell_y), []).append(index)
                assignments += 1
                if assignments > MAX_GRID_ASSIGNMENTS:
                    return None, u"线段跨越网格过多，已停止精确自相交分析"
    pairs = set()
    for indexes in cells.values():
        for left_index in range(len(indexes)):
            for right_index in range(left_index + 1, len(indexes)):
                left = indexes[left_index]
                right = indexes[right_index]
                if left != right:
                    pairs.add((min(left, right), max(left, right)))
                    if len(pairs) > MAX_CANDIDATE_PAIRS:
                        return None, u"候选线段对超过安全上限，已停止精确自相交分析"
    return sorted(pairs), u""


def _segments_are_adjacent(left, right):
    if (left["part_no"], left["ring_no"]) != (right["part_no"], right["ring_no"]):
        return False
    difference = abs(left["item_no"] - right["item_no"])
    if difference == 1:
        return True
    return (left["closed"] and right["closed"] and
            difference == left["ring_segment_count"] - 1)


def _cross(left, right):
    return left[0] * right[1] - left[1] * right[0]


def _subtract(left, right):
    return left[0] - right[0], left[1] - right[1]


def _segment_intersection(left, right):
    point = left["start"]
    other = right["start"]
    vector = _subtract(left["end"], point)
    other_vector = _subtract(right["end"], other)
    offset = _subtract(other, point)
    denominator = _cross(vector, other_vector)
    scale = max(1.0, distance(left["start"], left["end"]),
                distance(right["start"], right["end"]))
    epsilon = EPSILON * scale * scale
    if abs(denominator) > epsilon:
        left_ratio = _cross(offset, other_vector) / denominator
        right_ratio = _cross(offset, vector) / denominator
        if -EPSILON <= left_ratio <= 1.0 + EPSILON and -EPSILON <= right_ratio <= 1.0 + EPSILON:
            return (point[0] + left_ratio * vector[0],
                    point[1] + left_ratio * vector[1], u"精确")
        return None
    if abs(_cross(offset, vector)) > epsilon:
        return None
    axis = 0 if abs(vector[0]) >= abs(vector[1]) else 1
    denominator_axis = vector[axis]
    if abs(denominator_axis) <= EPSILON:
        if same_point(point, other):
            return point[0], point[1], u"候选"
        return None
    first = (other[axis] - point[axis]) / denominator_axis
    second = (right["end"][axis] - point[axis]) / denominator_axis
    low = max(0.0, min(first, second))
    high = min(1.0, max(first, second))
    if high < low - EPSILON:
        return None
    ratio = (low + high) / 2.0
    return point[0] + ratio * vector[0], point[1] + ratio * vector[1], u"候选"


def find_self_intersections(geometry, tolerance=EPSILON):
    segments = geometry_segments(geometry, tolerance)
    pairs, degraded = _candidate_pairs(segments)
    if pairs is None:
        return [], degraded
    locations = []
    seen = set()
    for left_index, right_index in pairs:
        left = segments[left_index]
        right = segments[right_index]
        if _segments_are_adjacent(left, right):
            continue
        result = _segment_intersection(left, right)
        if result is None:
            continue
        x_value, y_value, precision = result
        key = (round(x_value, 10), round(y_value, 10))
        if key in seen:
            continue
        seen.add(key)
        locations.append(make_location(
            x_value, y_value, precision, left["part_no"], left["ring_no"],
            left["item_no"], right["item_no"], detail=u"非相邻线段相交"))
        if len(locations) >= MAX_LOCATIONS:
            degraded = u"错误点超过 %s 个，仅保留前 %s 个" % (MAX_LOCATIONS, MAX_LOCATIONS)
            break
    return locations, degraded


def _small_angle(previous, current, following):
    left = _subtract(previous, current)
    right = _subtract(following, current)
    left_length = math.hypot(left[0], left[1])
    right_length = math.hypot(right[0], right[1])
    if left_length <= EPSILON or right_length <= EPSILON:
        return None
    cosine = (left[0] * right[0] + left[1] * right[1]) / (left_length * right_length)
    cosine = max(-1.0, min(1.0, cosine))
    return math.degrees(math.acos(cosine))


def sharp_angles_in_ring(points, is_hole, threshold, part_no=1, ring_no=1):
    if len(points) > 1 and same_point(points[0], points[-1]):
        points = points[:-1]
    if len(points) < 3:
        return []
    area = signed_area(points)
    if abs(area) <= EPSILON:
        return []
    orientation = 1.0 if area > 0 else -1.0
    locations = []
    for index, current in enumerate(points):
        previous = points[index - 1]
        following = points[(index + 1) % len(points)]
        small = _small_angle(previous, current, following)
        if small is None:
            continue
        incoming = _subtract(current, previous)
        outgoing = _subtract(following, current)
        turn = _cross(incoming, outgoing)
        if abs(turn) <= EPSILON:
            ring_angle = small if small < 90.0 else 180.0
        elif turn * orientation > 0:
            ring_angle = small
        else:
            ring_angle = 360.0 - small
        polygon_angle = 360.0 - ring_angle if is_hole else ring_angle
        if polygon_angle <= float(threshold) + 1.0e-10:
            locations.append(make_location(
                current[0], current[1], u"精确", part_no, ring_no, index + 1,
                angle=polygon_angle,
                detail=u"内部夹角 %.6f°，阈值 %.6f°" %
                       (polygon_angle, float(threshold))))
    return locations


def find_sharp_angles(geometry, threshold, tolerance=EPSILON):
    if geometry is None or float(threshold) <= 0:
        return []
    locations = []
    for ring in extract_rings(geometry, tolerance):
        locations.extend(sharp_angles_in_ring(
            ring["points"], ring["is_hole"], threshold,
            ring["part_no"], ring["ring_no"]))
        if len(locations) >= MAX_LOCATIONS:
            return locations[:MAX_LOCATIONS]
    return locations


def locate_problem(geometry, problem_code, tolerance=EPSILON):
    key = clean_problem_key(problem_code)
    if geometry is None:
        return [], u""
    if u"self intersection" in key or u"self_intersection" in key:
        return find_self_intersections(geometry, tolerance)
    if u"duplicate vertex" in key or u"duplicate_vertex" in key:
        return find_duplicate_vertices(geometry, tolerance), u""
    if u"short segment" in key or u"short_segment" in key:
        return find_short_segments(geometry, tolerance), u""
    if u"unclosed ring" in key or u"unclosed_ring" in key:
        return find_unclosed_rings(geometry, tolerance), u""
    return [], u""


def fallback_location(geometry, detail=u""):
    if geometry is None:
        return None
    try:
        point = geometry.labelPoint
        if point is None:
            return None
        x_value, y_value = point_xy(point)
        return make_location(
            x_value, y_value, u"要素级",
            detail=detail or u"仅用于定位错误要素，不代表真实错误位置")
    except Exception:
        return None


def best_precision(locations):
    ranks = {u"无位置": 0, u"要素级": 1, u"候选": 2, u"精确": 3}
    best = u"无位置"
    for location in locations:
        precision = location.get("precision", u"无位置")
        if ranks.get(precision, 0) > ranks.get(best, 0):
            best = precision
    return best


def location_sort_key(location):
    return (int(location.get("part_no", 0)), int(location.get("ring_no", 0)),
            int(location.get("item_no", 0)), float(location.get("x", 0.0)),
            float(location.get("y", 0.0)))
