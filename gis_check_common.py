# -*- coding: gbk -*-
"""Shared helpers for ArcGIS Desktop 10.2 / Python 2.7 tools."""

import codecs
import datetime
import os
import re
import shutil
import sys
import traceback

import arcpy


try:
    text_type = unicode
except NameError:
    text_type = str


arcpy.env.overwriteOutput = True


def to_unicode(value):
    if value is None:
        return u""
    if isinstance(value, text_type):
        return value
    if isinstance(value, str):
        for encoding in ("gbk", "utf-8", "mbcs"):
            try:
                return value.decode(encoding)
            except Exception:
                pass
        return value.decode("gbk", "replace")
    try:
        return text_type(value)
    except Exception:
        pass
    try:
        representation = repr(value)
    except Exception:
        representation = None
    if representation is not None:
        if isinstance(representation, text_type):
            return representation
        if isinstance(representation, str):
            for encoding in ("gbk", "utf-8", "mbcs"):
                try:
                    return representation.decode(encoding)
                except Exception:
                    pass
            return representation.decode("gbk", "replace")
    try:
        class_name = value.__class__.__name__
        if not isinstance(class_name, text_type):
            class_name = class_name.decode("ascii", "replace")
    except Exception:
        class_name = u"UnknownObject"
    return u"<%s：内容无法转换>" % class_name


def gbk_safe_text(value):
    """Return Unicode that can be encoded by Python 2's GBK codec."""
    text = to_unicode(value)
    try:
        return text.encode("gbk", "backslashreplace").decode("gbk")
    except Exception:
        return text.encode("gbk", "replace").decode("gbk")


def exception_text(exc):
    """Return useful diagnostics even when an ArcPy exception cannot stringify."""
    active_traceback = sys.exc_info()[2]
    try:
        original_trace_text = to_unicode(traceback.format_exc()).strip()
    except Exception:
        original_trace_text = u""
    try:
        class_name = exc.__class__.__name__
        if not isinstance(class_name, text_type):
            class_name = class_name.decode("ascii", "replace")
    except Exception:
        class_name = u"UnknownException"

    parts = [u"异常类型：%s" % class_name]
    try:
        arguments = getattr(exc, "args", ()) or ()
    except Exception:
        arguments = ()
    if arguments:
        argument_text = []
        for index, value in enumerate(arguments):
            try:
                argument_text.append(to_unicode(value))
            except Exception:
                argument_text.append(u"<参数 %s 无法转换>" % (index + 1))
        parts.append(u"异常参数：%s" % u" | ".join(argument_text))

    try:
        representation = to_unicode(repr(exc)).strip()
    except Exception:
        representation = u""
    if representation:
        parts.append(u"异常 repr：%s" % representation)

    try:
        arc_messages = to_unicode(arcpy.GetMessages(2)).strip()
    except Exception as message_exc:
        arc_messages = u"读取失败（%s）" % to_unicode(message_exc)
    if arc_messages:
        parts.append(u"ArcPy 错误消息：%s" % arc_messages)

    trace_text = original_trace_text
    if not trace_text or trace_text == u"NoneType: None":
        try:
            if active_traceback is not None:
                trace_text = to_unicode(u"".join(
                    [to_unicode(item) for item in traceback.format_tb(active_traceback)])).strip()
        except Exception:
            trace_text = u""
    if trace_text:
        parts.append(u"Python traceback：%s" % trace_text)
    else:
        parts.append(u"Python traceback：<当前环境未能生成调用栈文本>")
    return gbk_safe_text(u"\n".join(parts))


def clean_text(value):
    return to_unicode(value).strip()


def message(value):
    arcpy.AddMessage(gbk_safe_text(value))


def warning(value):
    arcpy.AddWarning(gbk_safe_text(value))


def error(value):
    arcpy.AddError(gbk_safe_text(value))


def execute_tool(main_function):
    try:
        main_function()
    except arcpy.ExecuteError:
        error(arcpy.GetMessages(2))
        raise
    except Exception:
        error(to_unicode(traceback.format_exc()))
        raise


def parse_bool(value, default=False):
    text = clean_text(value).lower()
    if not text:
        return default
    return text in (u"true", u"1", u"yes", u"y", u"是", u"启用")


def parse_float(value, default=0.0):
    text = clean_text(value)
    if not text:
        return default
    try:
        return float(text)
    except Exception:
        return default


def parse_int(value, default=0):
    text = clean_text(value)
    if not text:
        return default
    try:
        return int(float(text))
    except Exception:
        return default


def split_names(value):
    text = clean_text(value).replace(u"，", u",")
    return [item.strip() for item in text.split(u",") if item.strip()]


def timestamp():
    return datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def ensure_folder(path):
    path = clean_text(path)
    if not path:
        raise ValueError(u"输出目录不能为空")
    if not os.path.isdir(path):
        os.makedirs(path)
    return path


def output_folder(location):
    location = clean_text(location)
    if location.lower().endswith(u".gdb"):
        return ensure_folder(os.path.dirname(location))
    return ensure_folder(location)


def _file_gdb_path(path):
    path = clean_text(path)
    lower_path = path.lower()
    start = 0
    while True:
        index = lower_path.find(u".gdb", start)
        if index < 0:
            return u""
        end = index + 4
        if end == len(path) or path[end] in (u"\\", u"/"):
            return path[:end]
        start = end


def _safe_file_part(value, default=u"GIS"):
    text = re.sub(u"[^0-9A-Za-z_\u4e00-\u9fff]+", u"_", clean_text(value))
    text = text.strip(u"_") or default
    return text[:60].rstrip(u"_") or default


def source_result_part(source):
    raw = _strip_outer_quotes(source)
    catalog = raw
    try:
        desc = arcpy.Describe(raw)
        catalog = _catalog_path(desc, raw)
    except Exception:
        pass

    gdb_path = _file_gdb_path(catalog)
    if gdb_path:
        return _safe_file_part(os.path.splitext(os.path.basename(gdb_path))[0])

    lower_catalog = clean_text(catalog).lower()
    if lower_catalog.endswith(u".mdb") or lower_catalog.endswith(u".shp"):
        return _safe_file_part(os.path.splitext(os.path.basename(catalog))[0])
    base = os.path.basename(clean_text(catalog).rstrip(u"\\/"))
    return _safe_file_part(os.path.splitext(base)[0])


def result_gdb_name(*sources):
    parts = []
    seen = set()
    for source in sources:
        if not clean_text(source):
            continue
        part = source_result_part(source)
        key = part.upper()
        if key not in seen:
            parts.append(part)
            seen.add(key)
    prefix = u"_".join(parts) if parts else u"GIS"
    prefix = _safe_file_part(prefix)[:100].rstrip(u"_") or u"GIS"
    return prefix + u"_检查结果.gdb"


def ensure_result_gdb(location, *sources):
    location = clean_text(location)
    if location.lower().endswith(u".gdb"):
        folder = ensure_folder(os.path.dirname(location))
        gdb_name = os.path.basename(location)
        gdb_path = location
    else:
        folder = ensure_folder(location)
        gdb_name = result_gdb_name(*sources)
        gdb_path = os.path.join(folder, gdb_name)
    if not arcpy.Exists(gdb_path):
        arcpy.CreateFileGDB_management(folder, gdb_name)
    message(u"检查结果 GDB：%s" % gdb_path)
    return gdb_path


def report_file(location, file_name):
    return os.path.join(output_folder(location), clean_text(file_name))


def delete_if_exists(path):
    if path and arcpy.Exists(path):
        arcpy.Delete_management(path)


def safe_name(name, workspace):
    text = re.sub(u"[^0-9A-Za-z_\u4e00-\u9fff]+", u"_", clean_text(name))
    text = text.strip(u"_") or u"RESULT"
    if text[0].isdigit():
        text = u"R" + text
    return arcpy.ValidateTableName(text, workspace)


def output_path(workspace, name):
    return os.path.join(workspace, safe_name(name, workspace))


def temp_path(workspace, prefix):
    return arcpy.CreateUniqueName(safe_name(prefix, workspace), workspace)


def dataset_name(dataset):
    desc = arcpy.Describe(dataset)
    name = getattr(desc, "baseName", None) or getattr(desc, "name", None)
    if not name:
        name = os.path.basename(clean_text(dataset))
    return clean_text(name)


def _strip_outer_quotes(value):
    text = clean_text(value)
    if len(text) >= 2 and text[0] == text[-1] and text[0] in (u"'", u'"'):
        return text[1:-1].strip()
    return text


def _catalog_path(desc, fallback):
    path = clean_text(getattr(desc, "catalogPath", u""))
    if path:
        return path
    data_element = getattr(desc, "dataElement", None)
    path = clean_text(getattr(data_element, "catalogPath", u""))
    return path or clean_text(fallback)


def is_feature_dataset_in_parent_workspace(catalog_path):
    catalog_path = clean_text(catalog_path)
    parent = clean_text(os.path.dirname(catalog_path))
    target_name = clean_text(os.path.basename(catalog_path)).upper()
    if not parent or not target_name:
        return False
    try:
        parent_desc = arcpy.Describe(parent)
        parent_type = clean_text(getattr(parent_desc, "dataType", u"")).lower()
        if parent_type not in (u"workspace", u"filegeodatabase", u"personalgeodatabase"):
            return False
    except Exception:
        return False
    previous_workspace = arcpy.env.workspace
    try:
        arcpy.env.workspace = parent
        datasets = arcpy.ListDatasets(u"", u"Feature") or []
        return target_name in [clean_text(item).upper() for item in datasets]
    except Exception:
        return False
    finally:
        arcpy.env.workspace = previous_workspace


class FeatureDatasetShadowError(ValueError):
    pass


def _feature_dataset_shadow_info(catalog_path):
    try:
        if os.path.isfile(catalog_path):
            return True, os.path.getsize(catalog_path)
    except OSError:
        pass
    return False, None


def _workspace_shadow_records(workspace):
    records = []
    previous_workspace = arcpy.env.workspace
    try:
        arcpy.env.workspace = workspace
        datasets = arcpy.ListDatasets(u"", u"Feature") or []
        for dataset in datasets:
            dataset_name = clean_text(dataset)
            dataset_path = os.path.join(workspace, dataset_name)
            exists, size = _feature_dataset_shadow_info(dataset_path)
            if exists:
                records.append({
                    "name": dataset_name,
                    "path": dataset_path,
                    "size": size,
                })
    finally:
        arcpy.env.workspace = previous_workspace
    return records


def _input_shadow_records(input_info):
    catalog = clean_text(input_info["catalog_path"])
    source_gdb = _file_gdb_path(catalog)
    if not source_gdb or not source_gdb.lower().endswith(u".gdb"):
        return source_gdb, []

    data_type_key = clean_text(input_info["data_type"]).lower()
    if data_type_key == u"featuredataset":
        exists, size = _feature_dataset_shadow_info(catalog)
        if exists:
            return source_gdb, [{
                "name": clean_text(os.path.basename(catalog)),
                "path": catalog,
                "size": size,
            }]
        return source_gdb, []
    if data_type_key in (u"workspace", u"filegeodatabase"):
        return source_gdb, _workspace_shadow_records(source_gdb)
    return source_gdb, []


def _unique_repair_gdb_path(source_gdb, repair_location):
    folder = output_folder(repair_location)
    source_root = os.path.normcase(os.path.abspath(source_gdb)).rstrip(os.sep) + os.sep
    folder_root = os.path.normcase(os.path.abspath(folder)).rstrip(os.sep) + os.sep
    if folder_root.startswith(source_root):
        raise ValueError(u"修复副本不能创建在源 GDB 内部，请选择普通输出文件夹")

    base = _safe_file_part(os.path.splitext(os.path.basename(source_gdb))[0])
    prefix = u"%s_修复副本_%s" % (base, timestamp())
    index = 1
    while True:
        suffix = u"" if index == 1 else u"_%s" % index
        candidate = os.path.join(folder, prefix + suffix + u".gdb")
        if not os.path.exists(candidate) and not arcpy.Exists(candidate):
            return candidate
        index += 1


def _delete_generated_gdb(path):
    try:
        arcpy.ClearWorkspaceCache_management()
    except Exception:
        pass
    try:
        if arcpy.Exists(path):
            arcpy.Delete_management(path)
        elif os.path.isdir(path):
            shutil.rmtree(path)
    except Exception as exc:
        warning(u"清理未完成的修复副本失败：%s；%s" % (path, to_unicode(exc)))


def _repair_shadowed_input(input_info, repair_location, diagnostics):
    source_gdb, records = _input_shadow_records(input_info)
    if not records:
        return None
    if not repair_location:
        record = records[0]
        _raise_feature_dataset_shadow(record["path"], record["size"], diagnostics)
    for record in records:
        if record["size"] != 0:
            diagnostics.append(u"同名普通文件不是 0 字节，禁止自动处理")
            _raise_feature_dataset_shadow(record["path"], record["size"], diagnostics)

    repaired_gdb = _unique_repair_gdb_path(source_gdb, repair_location)
    message(u"检测到与要素数据集同名的 0 字节普通文件，共 %s 个。" % len(records))
    message(u"原始 GDB 不会被修改：%s" % source_gdb)
    message(u"正在创建修复副本：%s" % repaired_gdb)

    try:
        arcpy.Copy_management(source_gdb, repaired_gdb)
        for record in records:
            copied_shadow = os.path.join(repaired_gdb, record["name"])
            exists, size = _feature_dataset_shadow_info(copied_shadow)
            if not exists or size != 0:
                raise ValueError(u"修复副本中的遮挡文件状态异常：%s" % copied_shadow)
            os.remove(copied_shadow)
            message(u"已处理修复副本中的 0 字节文件：%s" % copied_shadow)

        arcpy.ClearWorkspaceCache_management()
        previous_workspace = arcpy.env.workspace
        try:
            arcpy.env.workspace = repaired_gdb
            dataset_names = arcpy.ListDatasets(u"", u"Feature") or []
            dataset_keys = set([clean_text(name).upper() for name in dataset_names])
            total_count = len(arcpy.ListFeatureClasses() or [])
            for dataset_name in dataset_names:
                total_count += len(arcpy.ListFeatureClasses(
                    u"", u"All", dataset_name) or [])
            for record in records:
                if record["name"].upper() not in dataset_keys:
                    raise ValueError(u"修复后未找到要素数据集：%s" % record["name"])
                repaired_dataset = os.path.join(repaired_gdb, record["name"])
                repaired_type = clean_text(
                    getattr(arcpy.Describe(repaired_dataset), "dataType", u""))
                if repaired_type.lower() != u"featuredataset":
                    raise ValueError(u"修复后数据类型仍不正确：%s" % repaired_dataset)
        finally:
            arcpy.env.workspace = previous_workspace

        catalog = clean_text(input_info["catalog_path"])
        relative = catalog[len(source_gdb):].lstrip(u"\\/")
        repaired_source = (os.path.join(repaired_gdb, relative)
                           if relative else repaired_gdb)
        message(u"修复副本验证通过，共发现 %s 个要素类。" % total_count)
        message(u"本次检查将使用修复副本：%s" % repaired_source)
        return {
            "source": repaired_source,
            "gdb": repaired_gdb,
            "feature_class_count": total_count,
        }
    except Exception as exc:
        _delete_generated_gdb(repaired_gdb)
        raise ValueError(u"自动创建修复副本失败，原始 GDB 未修改：%s" % to_unicode(exc))


def _raise_feature_dataset_shadow(catalog_path, size, diagnostics):
    diagnostics.append(u"GDB 内发现同名普通文件：%s（%s 字节）" %
                       (catalog_path, size if size is not None else u"未知"))
    for item in diagnostics:
        message(u"输入诊断：%s" % item)
    raise FeatureDatasetShadowError(
        u"发现与要素数据集同名的普通文件，真正的要素数据集被遮挡。\n"
        u"请先关闭 ArcMap 和 ArcCatalog，完整备份 GDB，再到资源管理器中仅删除或改名"
        u"上述普通文件；不要在 ArcCatalog 中删除同名要素数据集。\n%s" %
        u"\n".join(diagnostics))


def describe_input(source):
    raw = _strip_outer_quotes(source)
    if not raw:
        raise ValueError(u"输入数据不能为空")
    try:
        desc = arcpy.Describe(raw)
    except Exception as exc:
        raise ValueError(u"无法识别输入数据：%s；Describe 错误：%s" %
                         (raw, to_unicode(exc)))
    catalog = _catalog_path(desc, raw)
    data_type = clean_text(getattr(desc, "dataType", u""))
    type_inferred = False
    if data_type.lower() == u"file" and is_feature_dataset_in_parent_workspace(catalog):
        data_type = u"FeatureDataset"
        type_inferred = True
    shadow_file, shadow_file_size = False, None
    if data_type.lower() == u"featuredataset":
        shadow_file, shadow_file_size = _feature_dataset_shadow_info(catalog)
    return {
        "raw": raw,
        "catalog_path": catalog,
        "data_type": data_type,
        "type_inferred": type_inferred,
        "feature_dataset_shadow_file": shadow_file,
        "feature_dataset_shadow_size": shadow_file_size,
        "describe": desc
    }


def feature_dataset_name(dataset):
    try:
        desc = arcpy.Describe(dataset)
        parent = clean_text(getattr(desc, "path", u""))
        if not parent:
            return u""
        parent_desc = arcpy.Describe(parent)
        parent_type = clean_text(getattr(parent_desc, "dataType", u"")).lower()
        if parent_type == u"featuredataset":
            return dataset_name(parent)
    except Exception:
        pass
    return u""


def _feature_info(path, feature_dataset=u""):
    path = clean_text(path)
    try:
        name = dataset_name(path)
    except Exception:
        name = clean_text(os.path.splitext(os.path.basename(path))[0])
    return {
        "path": path,
        "name": name,
        "feature_dataset": clean_text(feature_dataset),
    }


def _feature_class_path(workspace, feature_dataset, name):
    name = clean_text(name)
    if os.path.isabs(name):
        return name
    normalized = name.replace(u"/", os.sep).replace(u"\\", os.sep)
    dataset_name_key = clean_text(feature_dataset).lower()
    first_part = clean_text(normalized.split(os.sep)[0]).lower()
    if dataset_name_key and first_part == dataset_name_key:
        return os.path.join(workspace, normalized)
    return os.path.join(workspace, feature_dataset, normalized)


def _workspace_feature_infos(workspace, diagnostics):
    results = []
    previous_workspace = arcpy.env.workspace
    try:
        arcpy.env.workspace = workspace
        root_names = arcpy.ListFeatureClasses() or []
        diagnostics.append(u"工作空间根目录发现 %s 个要素类" % len(root_names))
        for name in root_names:
            results.append(_feature_info(os.path.join(workspace, name), u""))

        datasets = arcpy.ListDatasets(u"", u"Feature") or []
        diagnostics.append(u"工作空间发现 %s 个要素数据集" % len(datasets))
        for feature_dataset in sorted(datasets, key=lambda item: clean_text(item).lower()):
            dataset_path = os.path.join(workspace, feature_dataset)
            shadow_file, shadow_size = _feature_dataset_shadow_info(dataset_path)
            if shadow_file:
                _raise_feature_dataset_shadow(dataset_path, shadow_size, diagnostics)

            arcpy.env.workspace = workspace
            parent_names = arcpy.ListFeatureClasses(u"", u"All", feature_dataset) or []
            diagnostics.append(u"要素数据集 %s 通过父工作空间发现 %s 个要素类" %
                               (clean_text(feature_dataset), len(parent_names)))
            for name in parent_names:
                results.append(_feature_info(
                    _feature_class_path(workspace, feature_dataset, name), feature_dataset))

            try:
                arcpy.env.workspace = dataset_path
                direct_names = arcpy.ListFeatureClasses() or []
                diagnostics.append(u"要素数据集 %s 作为直接工作空间发现 %s 个要素类" %
                                   (clean_text(feature_dataset), len(direct_names)))
                for name in direct_names:
                    results.append(_feature_info(
                        _feature_class_path(workspace, feature_dataset, name), feature_dataset))
            except Exception as exc:
                diagnostics.append(u"要素数据集 %s 直接工作空间枚举失败：%s" %
                                   (clean_text(feature_dataset), to_unicode(exc)))
    except FeatureDatasetShadowError:
        raise
    except Exception as exc:
        diagnostics.append(u"显式枚举工作空间失败：%s" % to_unicode(exc))
    finally:
        arcpy.env.workspace = previous_workspace
    return results


def _feature_dataset_infos(feature_dataset_path, diagnostics):
    results = []
    desc = arcpy.Describe(feature_dataset_path)
    workspace = clean_text(getattr(desc, "path", u""))
    feature_dataset = clean_text(getattr(desc, "baseName", u"") or
                                 getattr(desc, "name", u"") or
                                 os.path.basename(feature_dataset_path))
    previous_workspace = arcpy.env.workspace
    try:
        arcpy.env.workspace = workspace
        parent_names = arcpy.ListFeatureClasses(u"", u"All", feature_dataset) or []
        diagnostics.append(u"要素数据集 %s 通过父工作空间发现 %s 个要素类" %
                           (feature_dataset, len(parent_names)))
        for name in parent_names:
            results.append(_feature_info(
                _feature_class_path(workspace, feature_dataset, name), feature_dataset))

        arcpy.env.workspace = feature_dataset_path
        direct_names = arcpy.ListFeatureClasses() or []
        diagnostics.append(u"要素数据集 %s 作为直接工作空间发现 %s 个要素类" %
                           (feature_dataset, len(direct_names)))
        for name in direct_names:
            results.append(_feature_info(
                _feature_class_path(workspace, feature_dataset, name), feature_dataset))
    except Exception as exc:
        diagnostics.append(u"显式枚举要素数据集失败：%s" % to_unicode(exc))
    finally:
        arcpy.env.workspace = previous_workspace
    return results


def _folder_feature_infos(folder, diagnostics):
    results = []
    shapefile_count = 0
    workspace_count = 0
    for current, dir_names, file_names in os.walk(folder):
        geodatabases = [name for name in dir_names
                        if clean_text(name).lower().endswith(u".gdb")]
        dir_names[:] = [name for name in dir_names if name not in geodatabases]
        for name in sorted(geodatabases, key=lambda item: clean_text(item).lower()):
            workspace_count += 1
            results.extend(_workspace_feature_infos(os.path.join(current, name), diagnostics))
        for name in sorted(file_names, key=lambda item: clean_text(item).lower()):
            lower_name = clean_text(name).lower()
            path = os.path.join(current, name)
            if lower_name.endswith(u".shp"):
                shapefile_count += 1
                results.append(_feature_info(path, u""))
            elif lower_name.endswith(u".mdb"):
                workspace_count += 1
                results.extend(_workspace_feature_infos(path, diagnostics))
    diagnostics.append(u"文件夹递归发现 %s 个 Shapefile、%s 个地理数据库" %
                       (shapefile_count, workspace_count))
    return results


def _describe_feature_infos(source, diagnostics):
    results = []

    def visit(desc, feature_dataset, parent_catalog):
        data_type = clean_text(getattr(desc, "dataType", u"")).lower()
        name = clean_text(getattr(desc, "baseName", u"") or
                          getattr(desc, "name", u""))
        fallback = os.path.join(parent_catalog, name) if name else parent_catalog
        catalog_path = _catalog_path(desc, fallback)
        if data_type in (u"featureclass", u"featurelayer", u"shapefile"):
            results.append(_feature_info(catalog_path, feature_dataset))
            return

        next_dataset = feature_dataset
        if data_type == u"featuredataset":
            next_dataset = name or clean_text(os.path.basename(catalog_path))
        if data_type not in (
                u"workspace", u"filegeodatabase", u"personalgeodatabase",
                u"featuredataset"):
            return
        try:
            children = getattr(desc, "children", []) or []
        except Exception as exc:
            diagnostics.append(u"Describe.children 读取失败：%s" % to_unicode(exc))
            return
        for child in children:
            visit(child, next_dataset, catalog_path)

    try:
        desc = arcpy.Describe(source)
        data_type = clean_text(getattr(desc, "dataType", u"")).lower()
        if data_type == u"file" and is_feature_dataset_in_parent_workspace(source):
            parent = clean_text(os.path.dirname(source))
            target = clean_text(os.path.basename(source)).upper()
            parent_desc = arcpy.Describe(parent)
            children = getattr(parent_desc, "children", []) or []
            matched = [child for child in children
                       if clean_text(getattr(child, "name", u"")).upper() == target]
            for child in matched:
                visit(child, u"", parent)
        else:
            visit(desc, u"", clean_text(os.path.dirname(source)))
        diagnostics.append(u"Describe.children 属性枚举发现 %s 个要素类" % len(results))
    except Exception as exc:
        diagnostics.append(u"Describe.children 属性枚举失败：%s" % to_unicode(exc))
    return results


def _ordered_feature_infos(results):
    unique = {}
    for item in results:
        path_key = os.path.normcase(os.path.normpath(clean_text(item["path"])))
        current = unique.get(path_key)
        if current is None or (not current["feature_dataset"] and item["feature_dataset"]):
            unique[path_key] = item
    return sorted(
        unique.values(),
        key=lambda item: (
            1 if item["feature_dataset"] else 0,
            clean_text(item["feature_dataset"]).lower(),
            clean_text(item["name"]).lower(),
            clean_text(item["path"]).lower()
        ))


def _clear_workspace_cache(catalog, data_type_key, diagnostics):
    target = catalog
    if data_type_key == u"featuredataset":
        target = clean_text(os.path.dirname(catalog))
    try:
        arcpy.ClearWorkspaceCache_management(target)
        diagnostics.append(u"已清理 ArcPy 工作空间缓存：%s" % target)
        return True
    except Exception as exc:
        diagnostics.append(u"清理 ArcPy 工作空间缓存失败：%s" % to_unicode(exc))
        return False


def _enumerate_input_feature_infos(catalog, data_type_key, diagnostics):
    results = []
    if data_type_key in (u"featureclass", u"featurelayer", u"shapefile"):
        results.append(_feature_info(catalog, feature_dataset_name(catalog)))
        diagnostics.append(u"输入按单个要素类处理")
    elif data_type_key == u"featuredataset":
        results.extend(_feature_dataset_infos(catalog, diagnostics))
        results.extend(_describe_feature_infos(catalog, diagnostics))
    elif data_type_key in (u"workspace", u"filegeodatabase", u"personalgeodatabase"):
        results.extend(_workspace_feature_infos(catalog, diagnostics))
        results.extend(_describe_feature_infos(catalog, diagnostics))
    elif data_type_key in (u"folder", u"filesystem") or os.path.isdir(catalog):
        results.extend(_folder_feature_infos(catalog, diagnostics))
    else:
        results.extend(_describe_feature_infos(catalog, diagnostics))
    return results


def list_feature_class_infos(source, repair_location=None):
    input_info = describe_input(source)
    original_raw = input_info["raw"]
    catalog = input_info["catalog_path"]
    data_type = input_info["data_type"]
    data_type_key = data_type.lower()
    type_diagnostic = data_type or u"<未知>"
    if input_info.get("type_inferred"):
        type_diagnostic += u"（由父工作空间属性确认；直接 Describe 返回 File）"
    diagnostics = [
        u"原始输入：%s" % input_info["raw"],
        u"真实路径：%s" % catalog,
        u"数据类型：%s" % type_diagnostic
    ]
    repair = _repair_shadowed_input(input_info, repair_location, diagnostics)
    if repair:
        input_info = describe_input(repair["source"])
        catalog = input_info["catalog_path"]
        data_type = input_info["data_type"]
        data_type_key = data_type.lower()
        diagnostics = [
            u"原始输入：%s" % original_raw,
            u"实际检查路径：%s" % catalog,
            u"数据类型：%s" % (data_type or u"<未知>"),
            u"已自动创建并验证修复副本：%s" % repair["gdb"],
        ]
    if input_info.get("feature_dataset_shadow_file"):
        size = input_info.get("feature_dataset_shadow_size")
        _raise_feature_dataset_shadow(catalog, size, diagnostics)
    results = _enumerate_input_feature_infos(catalog, data_type_key, diagnostics)
    ordered = _ordered_feature_infos(results)
    if (not ordered and data_type_key in (
            u"featuredataset", u"workspace", u"filegeodatabase",
            u"personalgeodatabase")):
        diagnostics.append(u"首次多方式枚举仍为 0，开始清理缓存并重试")
        _clear_workspace_cache(catalog, data_type_key, diagnostics)
        retry_results = _enumerate_input_feature_infos(catalog, data_type_key, diagnostics)
        results.extend(retry_results)
        ordered = _ordered_feature_infos(results)
    diagnostics.append(u"去重后共发现 %s 个要素类" % len(ordered))
    for item in diagnostics:
        message(u"输入诊断：%s" % item)
    if not ordered:
        if data_type_key == u"featuredataset":
            reason = u"要素数据集存在，但内部未发现要素类。"
        else:
            reason = u"未发现任何要素类。"
        raise ValueError(u"%s\n%s" % (reason, u"\n".join(diagnostics)))
    return ordered


def list_feature_classes(source, repair_location=None):
    return [item["path"] for item in list_feature_class_infos(
        source, repair_location)]


def field_map(dataset):
    return dict((clean_text(field.name).upper(), field) for field in arcpy.ListFields(dataset))


def find_field(dataset, requested_name):
    requested = clean_text(requested_name).upper()
    return field_map(dataset).get(requested)


def oid_field_name(dataset):
    return clean_text(arcpy.Describe(dataset).OIDFieldName)


def shape_field_name(dataset):
    return clean_text(arcpy.Describe(dataset).shapeFieldName)


def is_system_field(field):
    field_type = clean_text(field.type).upper()
    field_name = clean_text(field.name).upper()
    if getattr(field, "required", False):
        return True
    if field_type in (u"OID", u"GEOMETRY", u"RASTER", u"BLOB"):
        return True
    return field_name in (
        u"SHAPE_LENGTH", u"SHAPE_AREA", u"SHAPE.LEN", u"SHAPE.AREA",
        u"OBJECTID", u"FID"
    )


def require_polygon(dataset):
    shape_type = clean_text(arcpy.Describe(dataset).shapeType).lower()
    if shape_type != u"polygon":
        raise ValueError(u"只支持面图层：%s" % clean_text(dataset))


def geometry_is_empty(geometry):
    if geometry is None:
        return True
    part_count = getattr(geometry, "partCount", 0) or 0
    point_count = getattr(geometry, "pointCount", 0) or 0
    return part_count == 0 or point_count == 0


def spatial_reference_text(dataset):
    sr = arcpy.Describe(dataset).spatialReference
    name = clean_text(getattr(sr, "name", u""))
    code = getattr(sr, "factoryCode", 0) or 0
    return name, int(code)


def warn_if_area_not_metres(dataset):
    sr = arcpy.Describe(dataset).spatialReference
    sr_type = clean_text(getattr(sr, "type", u""))
    unit = clean_text(getattr(sr, "linearUnitName", u""))
    unit_key = unit.lower()
    good_units = (u"meter", u"meters", u"metre", u"metres", u"米")
    if sr_type.lower() != u"projected" or unit_key not in good_units:
        warning(u"%s 的坐标系不是明确的米制投影，SHAPE@AREA 可能不是平方米。" % dataset_name(dataset))
        return False
    return True


def area_factor_to_m2(unit):
    key = clean_text(unit).lower()
    if key in (u"公顷", u"ha", u"hectare", u"hectares"):
        return 10000.0
    if key in (u"亩", u"mu"):
        return 666.6666666667
    return 1.0


def percent(part, total):
    if total in (None, 0, 0.0):
        return 0.0
    return float(part or 0.0) * 100.0 / float(total)


def read_text_auto(path):
    with open(path, "rb") as stream:
        data = stream.read()
    for encoding in ("utf-8-sig", "gbk"):
        try:
            return data.decode(encoding)
        except Exception:
            pass
    return data.decode("gbk", "replace")


def read_config_rows(path):
    rows = []
    for raw_line in read_text_auto(path).splitlines():
        line = raw_line.strip()
        if not line or line.startswith(u"#"):
            continue
        delimiter = u"|" if u"|" in line else u"\t"
        rows.append([item.strip() for item in line.split(delimiter)])
    return rows


def tsv_cell(value):
    return gbk_safe_text(value).strip().replace(u"\t", u" ").replace(u"\r", u" ").replace(u"\n", u" ")


def write_tsv(path, headers, rows):
    with codecs.open(path, "w", "gbk") as stream:
        stream.write(u"\t".join([tsv_cell(item) for item in headers]) + u"\r\n")
        for row in rows:
            stream.write(u"\t".join([tsv_cell(item) for item in row]) + u"\r\n")
    return path


FIELD_ALIASES = {
    u"SEQ_NO": u"序号", u"LAYER": u"图层名称", u"SOURCE": u"源路径",
    u"FEATURE_DS": u"所属要素数据集", u"GEOM_TYPE": u"几何类型",
    u"FEAT_COUNT": u"要素数", u"FIELD_COUNT": u"字段数",
    u"SR_NAME": u"坐标系名称", u"WKID": u"坐标系WKID",
    u"HAS_Z": u"是否含Z值", u"HAS_M": u"是否含M值",
    u"NULL_GEOM": u"空几何数", u"STATUS": u"状态", u"NOTE": u"说明",
    u"FIELD_NAME": u"字段名称", u"CHECK_ITEM": u"检查项",
    u"EXPECTED": u"应为", u"ACTUAL": u"实际值", u"LEVEL": u"级别",
    u"DETAIL": u"说明", u"SOURCE_OID": u"源要素OID", u"SRC_OID": u"源要素OID",
    u"ISSUE": u"问题代码", u"BAD_VALUE": u"非法值", u"LEGAL_VALUE": u"合法值",
    u"KEY_VALUE": u"编号值", u"OCCURRENCES": u"重复次数",
    u"PROBLEM": u"原始问题", u"PROB_CODE": u"问题代码", u"PROB_NAME": u"问题名称",
    u"PROB_COUNT": u"问题数量", u"LOC_COUNT": u"定位点数", u"LOC_PREC": u"定位精度",
    u"PART_NO": u"部件序号", u"RING_NO": u"环序号", u"ITEM_NO": u"顶点或线段序号",
    u"RELATED_NO": u"关联线段序号", u"X_COORD": u"X坐标", u"Y_COORD": u"Y坐标",
    u"ANGLE_DEG": u"实际角度（度）", u"THRESH_DEG": u"阈值角度（度）",
    u"ADVICE": u"处理建议", u"STORED_RAW": u"字段原值", u"STORED_M2": u"字段面积平方米",
    u"GEOM_M2": u"几何面积平方米", u"DIFF_M2": u"差值平方米", u"DIFF_PCT": u"差值比例百分比",
    u"OID_A": u"源OID_A", u"OID_B": u"源OID_B", u"AREA_M2": u"面积平方米",
    u"OLD_OID": u"变更前OID", u"OLD_ID": u"变更前标识", u"OLD_CAT": u"变更前分类",
    u"OLD_CLASS": u"变更前分类", u"OLD_AREA": u"变更前面积平方米",
    u"OLD_IN_NEW": u"变更前落入变更后比例",
    u"NEW_OID": u"变更后OID", u"NEW_ID": u"变更后标识", u"NEW_CAT": u"变更后分类",
    u"NEW_CLASS": u"变更后分类", u"NEW_AREA": u"变更后面积平方米",
    u"NEW_IN_OLD": u"变更后落入变更前比例", u"IN_A_M2": u"落入A面积平方米",
    u"IN_A_PCT": u"落入A比例百分比", u"MATCH_M2": u"匹配面积平方米",
    u"OVERLAP_M2": u"重叠面积平方米", u"CHANGE_TYP": u"变化类型",
    u"AREA_HA": u"面积公顷", u"AREA_MU": u"面积亩", u"COUNT_PCT": u"条数占比百分比",
    u"AREA_PCT": u"面积占比百分比", u"BEFORE_CAT": u"变更前分类",
    u"AFTER_CAT": u"变更后分类", u"WARNING": u"大流量提醒", u"REASON": u"跳过原因",
    u"B_JOIN_ID": u"B要素编号", u"B_AREA_M2": u"B要素面积平方米",
    u"A_JOIN_ID": u"A要素编号", u"A_AREA_M2": u"A要素面积平方米",
    u"B_COV_M2": u"B覆盖A面积平方米", u"B_COV_PCT": u"B覆盖A比例百分比"
}


def field_alias(field_name, alias=None):
    explicit = clean_text(alias)
    if explicit:
        return explicit
    key = clean_text(field_name).upper()
    if key in FIELD_ALIASES:
        return FIELD_ALIASES[key]
    # Dynamic OLD_/NEW_ fields are used by tool 08.
    if key.endswith(u"_OID"):
        return (u"变更前OID" if key.startswith(u"OLD_") else u"变更后OID")
    if key.endswith(u"_ID"):
        return (u"变更前标识" if key.startswith(u"OLD_") else u"变更后标识")
    if key.endswith(u"_CAT") or key.endswith(u"_CLASS"):
        return (u"变更前分类" if key.startswith(u"OLD_") else u"变更后分类")
    return clean_text(field_name)


def add_field(dataset, field_name, field_type, length=None, alias=None):
    actual_alias = field_alias(field_name, alias)
    if clean_text(field_type).upper() == u"TEXT":
        arcpy.AddField_management(dataset, field_name, field_type,
                                   field_length=length or 255,
                                   field_alias=actual_alias)
    else:
        arcpy.AddField_management(dataset, field_name, field_type,
                                   field_alias=actual_alias)
    return field_name


def create_table(gdb, table_name, field_specs):
    table_name = safe_name(table_name, gdb)
    table_path = os.path.join(gdb, table_name)
    delete_if_exists(table_path)
    arcpy.CreateTable_management(gdb, table_name)
    for spec in field_specs:
        name = spec[0]
        field_type = spec[1]
        length = spec[2] if len(spec) > 2 else None
        alias = spec[3] if len(spec) > 3 else None
        add_field(table_path, name, field_type, length, alias)
    return table_path


def insert_rows(table, field_names, rows):
    cursor = arcpy.da.InsertCursor(table, field_names)
    try:
        for row in rows:
            cursor.insertRow(row)
    finally:
        del cursor


def create_polygon_fc(gdb, name, spatial_reference, field_specs):
    name = safe_name(name, gdb)
    path = os.path.join(gdb, name)
    delete_if_exists(path)
    arcpy.CreateFeatureclass_management(gdb, name, "POLYGON", "", "DISABLED", "DISABLED", spatial_reference)
    for spec in field_specs:
        field_name = spec[0]
        field_type = spec[1]
        length = spec[2] if len(spec) > 2 else None
        alias = spec[3] if len(spec) > 3 else None
        add_field(path, field_name, field_type, length, alias)
    return path


def create_point_fc(gdb, name, spatial_reference, field_specs):
    name = safe_name(name, gdb)
    path = os.path.join(gdb, name)
    delete_if_exists(path)
    arcpy.CreateFeatureclass_management(gdb, name, "POINT", "", "DISABLED", "DISABLED",
                                         spatial_reference)
    for spec in field_specs:
        field_name = spec[0]
        field_type = spec[1]
        length = spec[2] if len(spec) > 2 else None
        alias = spec[3] if len(spec) > 3 else None
        add_field(path, field_name, field_type, length, alias)
    return path


def unique_field_name(dataset, requested_name):
    workspace = clean_text(getattr(arcpy.Describe(dataset), "path", u"")) or dataset
    base = arcpy.ValidateFieldName(clean_text(requested_name), workspace)
    existing = set([clean_text(field.name).upper() for field in arcpy.ListFields(dataset)])
    candidate = base
    index = 1
    while clean_text(candidate).upper() in existing:
        candidate = arcpy.ValidateFieldName(u"%s_%s" % (base, index), workspace)
        index += 1
    return candidate


def _source_oid_field_map(dataset, source_oid_name):
    source_map = arcpy.FieldMap()
    source_map.addInputField(dataset, oid_field_name(dataset))
    output_field = source_map.outputField
    output_field.name = source_oid_name
    output_field.aliasName = field_alias(u"SOURCE_OID")
    # ArcGIS may convert a mapped OID to Short, which fails once OID > 32767.
    output_field.type = "Long"
    output_field.precision = 10
    output_field.scale = 0
    source_map.outputField = output_field
    return source_map


def copy_features_with_source_oid(dataset, oid_values, gdb, output_name):
    oid_values = sorted(set([int(item) for item in oid_values]))
    if not oid_values:
        return None, None
    output_name = safe_name(output_name, gdb)
    output = os.path.join(gdb, output_name)
    delete_if_exists(output)
    source_oid_name = unique_field_name(dataset, u"SOURCE_OID")
    mappings = arcpy.FieldMappings()
    mappings.addTable(dataset)
    mappings.addFieldMap(_source_oid_field_map(dataset, source_oid_name))
    arcpy.FeatureClassToFeatureClass_conversion(
        dataset, gdb, output_name, oid_where_clause(dataset, oid_values), mappings)
    return output, source_oid_name


def oid_where_clause(dataset, oid_values):
    values = sorted(set([int(value) for value in oid_values]))
    if not values:
        return u"1 = 0"
    oid_name = oid_field_name(dataset)
    delimited = arcpy.AddFieldDelimiters(dataset, oid_name)
    groups = []
    for index in range(0, len(values), 900):
        part = values[index:index + 900]
        groups.append(u"%s IN (%s)" % (delimited, u",".join([to_unicode(item) for item in part])))
    return u" OR ".join([u"(%s)" % item for item in groups])


def copy_features_by_oids(dataset, oid_values, gdb, output_name):
    oid_values = list(set([int(item) for item in oid_values]))
    if not oid_values:
        return None
    layer_name = u"lyr_%s" % timestamp()
    output = output_path(gdb, output_name)
    delete_if_exists(output)
    arcpy.MakeFeatureLayer_management(dataset, layer_name)
    try:
        arcpy.SelectLayerByAttribute_management(layer_name, "NEW_SELECTION", oid_where_clause(dataset, oid_values))
        arcpy.CopyFeatures_management(layer_name, output)
    finally:
        delete_if_exists(layer_name)
    return output


def field_type_key(value):
    key = clean_text(value).upper()
    aliases = {
        u"TEXT": u"STRING", u"STRING": u"STRING", u"文本": u"STRING",
        u"SHORT": u"SMALLINTEGER", u"SMALLINTEGER": u"SMALLINTEGER", u"短整型": u"SMALLINTEGER",
        u"LONG": u"INTEGER", u"INTEGER": u"INTEGER", u"长整型": u"INTEGER",
        u"FLOAT": u"SINGLE", u"SINGLE": u"SINGLE", u"单精度": u"SINGLE",
        u"DOUBLE": u"DOUBLE", u"双精度": u"DOUBLE",
        u"DATE": u"DATE", u"日期": u"DATE",
        u"GUID": u"GUID"
    }
    return aliases.get(key, key)


def value_is_empty(value):
    if value is None:
        return True
    return isinstance(value, (str, text_type)) and not clean_text(value)


def same_value_text(left, right):
    return clean_text(left) == clean_text(right)


def final_messages(table_path, report_path_value, error_feature_paths=None):
    message(u"结果表：%s" % table_path)
    message(u"文本报告：%s" % report_path_value)
    for path in error_feature_paths or []:
        if path:
            message(u"问题要素：%s" % path)
