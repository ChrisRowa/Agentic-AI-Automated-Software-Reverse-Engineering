"""
Program Knowledge Graph Builder.
Constructs a NetworkX-based graph from parsed AST/structural data.
Each node and edge carries evidence (file, line, tool, type).
Purely deterministic static analysis — zero synthetic mock fallbacks.
Supports multi-language entity modeling across Python, C, C++, Java, JavaScript,
TypeScript, Ada, and VHDL with explicit ambiguity and unresolved call tracking.
"""
import networkx as nx
import structlog
from pathlib import Path
from typing import Dict, List, Any, Optional, Tuple, Set
from collections import defaultdict

logger = structlog.get_logger(__name__)


class ProgramKnowledgeGraph:
    """
    Builds and manages the repository-level program knowledge graph (PKG).
    
    Nodes represent:
        PROJECT, DIRECTORY, FILE, MODULE, PACKAGE, CLASS, INTERFACE,
        FUNCTION, METHOD, VARIABLE, IMPORT, DEPENDENCY, API, DATABASE_ENTITY
    
    Edges represent:
        CONTAINS, DEFINES, CALLS, IMPORTS, DEPENDS_ON, INHERITS, IMPLEMENTS,
        REFERENCES, USES, DECLARES, OVERRIDES, CONNECTS_TO
    
    Every node and edge carries traceable source evidence.
    """

    def __init__(self, project_id: str):
        self.project_id = project_id
        self.graph = nx.MultiDiGraph()
        self.node_registry: Dict[str, Dict[str, Any]] = {}
        self.edge_evidence: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
        self.unresolved_calls: List[Dict[str, Any]] = []

    def build_from_parse_results(
        self,
        manifest: Dict[str, Any],
        parse_results: Dict[str, Any],
    ) -> Dict[str, Any]:
        """
        Build the full knowledge graph from discovery manifest and multi-language parse results.
        Returns serializable graph data and statistics.
        """
        logger.info("Building Program Knowledge Graph", project_id=self.project_id)

        # ── Step 1: Root Project Node ─────────────────────────────────────────
        project_node_id = f"PROJECT:{self.project_id}"
        self._add_node(
            node_id=project_node_id,
            node_type="PROJECT",
            label="Project Root",
            qualified_name=f"project::{self.project_id}",
            properties={"project_id": self.project_id},
        )

        # ── Step 2: Directory Hierarchy & File Nodes ──────────────────────────
        dir_nodes: Dict[str, str] = {}    # normalized_dir_path -> dir_node_id
        file_nodes: Dict[str, str] = {}   # rel_path -> file_node_id
        module_nodes: Dict[str, str] = {} # module_name -> module_node_id
        package_nodes: Dict[str, str] = {} # package_name -> package_node_id

        files = [f for f in manifest.get("files", []) if not f.get("is_ignored")]

        # Build directory nodes from file paths
        for file_rec in files:
            rel_path = file_rec["relative_path"].replace("\\", "/")
            parts = rel_path.split("/")
            
            # Directory ancestors
            for depth in range(1, len(parts)):
                dir_path = "/".join(parts[:depth])
                if dir_path not in dir_nodes:
                    dir_id = f"DIR:{dir_path}"
                    dir_name = parts[depth - 1]
                    self._add_node(
                        node_id=dir_id,
                        node_type="DIRECTORY",
                        label=dir_name,
                        qualified_name=dir_path,
                        file_path=dir_path,
                        properties={"depth": depth},
                    )
                    dir_nodes[dir_path] = dir_id

                    # Connect directory to its parent directory or project root
                    if depth == 1:
                        self._add_edge(
                            project_node_id, dir_id, "CONTAINS",
                            evidence={"type": "FILESYSTEM_TREE", "tool": "repository_discovery"},
                        )
                    else:
                        parent_path = "/".join(parts[:depth - 1])
                        parent_id = dir_nodes.get(parent_path, project_node_id)
                        self._add_edge(
                            parent_id, dir_id, "CONTAINS",
                            evidence={"type": "FILESYSTEM_TREE", "tool": "repository_discovery"},
                        )

            # File node
            file_id = f"FILE:{rel_path}"
            file_name = file_rec.get("filename") or Path(rel_path).name
            self._add_node(
                node_id=file_id,
                node_type="FILE",
                label=file_name,
                qualified_name=rel_path,
                file_path=rel_path,
                language=file_rec.get("language"),
                properties={
                    "extension": file_rec.get("extension") or (f".{file_name.split('.')[-1]}" if "." in file_name else ""),
                    "lines_of_code": file_rec.get("lines_of_code"),
                    "is_test": file_rec.get("is_test_file", False),
                    "is_config": file_rec.get("is_config_file", False),
                },
            )
            file_nodes[rel_path] = file_id
            # Also register raw relative_path if backslashes were present
            if file_rec["relative_path"] != rel_path:
                file_nodes[file_rec["relative_path"]] = file_id

            # Connect file to immediate parent directory or project root
            if len(parts) > 1:
                parent_dir = "/".join(parts[:-1])
                parent_dir_id = dir_nodes.get(parent_dir, project_node_id)
                self._add_edge(
                    parent_dir_id, file_id, "CONTAINS",
                    evidence={"file": rel_path, "type": "FILESYSTEM", "tool": "repository_discovery"},
                )
            else:
                self._add_edge(
                    project_node_id, file_id, "CONTAINS",
                    evidence={"file": rel_path, "type": "FILESYSTEM", "tool": "repository_discovery"},
                )

            # Module grouping
            module = file_rec.get("module_name")
            if module:
                if module not in module_nodes:
                    mod_id = f"MODULE:{module}"
                    self._add_node(
                        node_id=mod_id,
                        node_type="MODULE",
                        label=module,
                        qualified_name=module,
                        properties={"module": module},
                    )
                    module_nodes[module] = mod_id
                    self._add_edge(project_node_id, mod_id, "CONTAINS", {
                        "type": "MODULE_DISCOVERY", "tool": "repository_discovery"
                    })
                self._add_edge(module_nodes[module], file_id, "CONTAINS", {
                    "file": rel_path, "type": "MODULE_FILE", "tool": "repository_discovery"
                })

        # ── Step 3: Packages (Java, Ada, etc.) ────────────────────────────────
        for file_res in parse_results.get("file_results", []):
            pkg_name = file_res.get("package")
            file_rel = file_res.get("file")
            if pkg_name and file_rel in file_nodes:
                pkg_id = f"PACKAGE:{pkg_name}"
                if pkg_name not in package_nodes:
                    self._add_node(
                        node_id=pkg_id,
                        node_type="PACKAGE",
                        label=pkg_name,
                        qualified_name=pkg_name,
                        properties={"package": pkg_name},
                    )
                    package_nodes[pkg_name] = pkg_id
                    self._add_edge(project_node_id, pkg_id, "CONTAINS", {
                        "type": "PACKAGE_DECLARATION", "tool": "language_parser"
                    })
                self._add_edge(pkg_id, file_nodes[file_rel], "CONTAINS", {
                    "file": file_rel, "type": "PACKAGE_FILE", "tool": "language_parser"
                })

        # ── Step 4: Classes, Interfaces, Structs & Database Entities ──────────
        class_nodes: Dict[str, str] = {}       # qualified_name / name -> node_id
        interface_nodes: Dict[str, str] = {}   # qualified_name / name -> node_id
        db_entity_nodes: Dict[str, str] = {}   # qualified_name -> node_id
        function_nodes: Dict[str, str] = {}     # qualified_name / name -> node_id
        variable_nodes: Dict[str, str] = {}     # qualified_name -> node_id

        # Index of methods per class for OVERRIDES detection
        class_method_names: Dict[str, Dict[str, str]] = defaultdict(dict)  # cls_id -> {method_name: method_node_id}
        class_inheritance_map: Dict[str, List[str]] = defaultdict(list)     # cls_id -> [base_class_names]

        # 4a. Process Interfaces from parse_results
        for iface in parse_results.get("all_interfaces", []):
            iface_file = iface.get("file", "").replace("\\", "/")
            iface_name = iface.get("name", "UnknownInterface")
            iq = f"{iface_file}::{iface_name}"
            iface_id = f"INTERFACE:{iq}"

            self._add_node(
                node_id=iface_id,
                node_type="INTERFACE",
                label=iface_name,
                qualified_name=iq,
                file_path=iface_file,
                line_start=iface.get("line_start"),
                line_end=iface.get("line_end"),
                language=iface.get("language"),
                properties={
                    "extends": iface.get("extends", []),
                    "docstring": iface.get("docstring"),
                },
            )
            interface_nodes[iq] = iface_id
            interface_nodes[iface_name] = iface_id

            if iface_file in file_nodes:
                self._add_edge(file_nodes[iface_file], iface_id, "DEFINES", {
                    "file": iface_file,
                    "line_start": iface.get("line_start"),
                    "line_end": iface.get("line_end"),
                    "type": "AST_INTERFACE",
                    "tool": "language_parser",
                })
                self._add_edge(file_nodes[iface_file], iface_id, "CONTAINS", {
                    "file": iface_file,
                    "type": "AST_INTERFACE",
                    "tool": "language_parser",
                })

        # 4b. Process Classes / Structs / Entities
        for cls in parse_results.get("all_classes", []):
            cls_file = cls.get("file", "").replace("\\", "/")
            cls_name = cls.get("name", "UnknownClass")
            qualified = f"{cls_file}::{cls_name}"
            kind = cls.get("kind", "class").lower()
            bases = cls.get("bases", [])
            decorators = cls.get("decorators", [])

            # Check if this class is actually an interface (e.g. Java interface) or hardware module/entity
            is_interface = kind == "interface" or (cls.get("is_abstract") and kind == "interface")
            is_hardware_module = (
                kind in ("entity", "architecture", "component", "module")
                or any("vhdl" in str(d).lower() for d in decorators)
                or cls.get("language") == "VHDL"
            )
            if is_interface:
                node_type = "INTERFACE"
                cls_id = f"INTERFACE:{qualified}"
                interface_nodes[qualified] = cls_id
                interface_nodes[cls_name] = cls_id
            elif is_hardware_module:
                node_type = "MODULE"
                cls_id = f"MODULE:{qualified}"
                module_nodes[qualified] = cls_id
                module_nodes[cls_name] = cls_id
                class_nodes[qualified] = cls_id
                class_nodes[cls_name] = cls_id
            else:
                node_type = "CLASS"
                cls_id = f"CLASS:{qualified}"
                class_nodes[qualified] = cls_id
                class_nodes[cls_name] = cls_id

            self._add_node(
                node_id=cls_id,
                node_type=node_type,
                label=cls_name,
                qualified_name=qualified,
                file_path=cls_file,
                line_start=cls.get("line_start"),
                line_end=cls.get("line_end"),
                language=cls.get("language"),
                properties={
                    "bases": bases,
                    "implements": cls.get("implements", []),
                    "decorators": decorators,
                    "docstring": cls.get("docstring"),
                    "is_abstract": cls.get("is_abstract", False),
                    "kind": kind,
                    "hardware_type": f"vhdl_{kind}" if is_hardware_module else None,
                    "ports": cls.get("ports", []),
                    "generics": cls.get("generics", []),
                    "signals": cls.get("signals", []),
                },
            )

            # Connect FILE DEFINES CLASS & FILE CONTAINS CLASS
            if cls_file in file_nodes:
                self._add_edge(file_nodes[cls_file], cls_id, "DEFINES", {
                    "file": cls_file,
                    "line_start": cls.get("line_start"),
                    "line_end": cls.get("line_end"),
                    "type": "AST_DEFINITION",
                    "tool": "language_parser",
                })
                self._add_edge(file_nodes[cls_file], cls_id, "CONTAINS", {
                    "file": cls_file,
                    "type": "AST_CONTAINMENT",
                    "tool": "language_parser",
                })

            # Check for ORM / Database Entity detection
            is_db_entity = any(b in {"Base", "Model", "DeclarativeBase", "Entity", "db.Model"} for b in bases) or \
                           any("entity" in str(d).lower() or "table" in str(d).lower() for d in decorators)
            if is_db_entity:
                db_id = f"DATABASE_ENTITY:{qualified}"
                self._add_node(
                    node_id=db_id,
                    node_type="DATABASE_ENTITY",
                    label=f"Entity:{cls_name}",
                    qualified_name=qualified,
                    file_path=cls_file,
                    line_start=cls.get("line_start"),
                    line_end=cls.get("line_end"),
                    language=cls.get("language"),
                    properties={"table_entity": cls_name, "bases": bases},
                )
                db_entity_nodes[qualified] = db_id
                self._add_edge(cls_id, db_id, "DEFINES", {
                    "file": cls_file, "type": "ORM_ENTITY", "tool": "database_model_analyzer"
                })

            # Record bases for inheritance resolution
            class_inheritance_map[cls_id] = bases

            # Methods
            for method in cls.get("methods", []):
                mname = method.get("name", "unknown_method")
                mq = f"{cls_file}::{cls_name}.{mname}"
                mid = f"METHOD:{mq}"
                is_constructor = (
                    method.get("is_constructor", False)
                    or mname in {"__init__", "__new__", "constructor"}
                    or mname == cls_name
                )
                self._add_node(
                    node_id=mid,
                    node_type="METHOD",
                    label=mname,
                    qualified_name=mq,
                    file_path=cls_file,
                    line_start=method.get("line_start"),
                    line_end=method.get("line_end"),
                    language=cls.get("language"),
                    properties={
                        "parameters": method.get("parameters", []),
                        "return_type": method.get("return_type"),
                        "decorators": method.get("decorators", []),
                        "is_async": method.get("is_async", False),
                        "is_static": method.get("is_static", False),
                        "is_constructor": is_constructor,
                        "complexity": method.get("complexity_indicator", "LOW"),
                        "class_name": cls_name,
                        "class_id": cls_id,
                    },
                )
                function_nodes[mq] = mid
                function_nodes[f"{cls_name}.{mname}"] = mid
                # Register by simple method name as well for fallback lookup
                if mname not in function_nodes:
                    function_nodes[mname] = mid

                class_method_names[cls_id][mname] = mid

                self._add_edge(cls_id, mid, "DEFINES", {
                    "file": cls_file,
                    "line_start": method.get("line_start"),
                    "line_end": method.get("line_end"),
                    "type": "AST_METHOD",
                    "tool": "language_parser",
                })
                self._add_edge(cls_id, mid, "CONTAINS", {
                    "file": cls_file,
                    "line_start": method.get("line_start"),
                    "line_end": method.get("line_end"),
                    "type": "CLASS_CONTAINS_METHOD",
                    "tool": "language_parser",
                }, confidence=1.0)

            # Member variables / fields
            for var in cls.get("class_variables", []):
                var_name = var if isinstance(var, str) else var.get("name", "unknown")
                vq = f"{cls_file}::{cls_name}::{var_name}"
                vid = f"VARIABLE:{vq}"
                self._add_node(
                    node_id=vid,
                    node_type="VARIABLE",
                    label=var_name,
                    qualified_name=vq,
                    file_path=cls_file,
                    language=cls.get("language"),
                    properties={"scope": "class", "class_name": cls_name, "class_id": cls_id},
                )
                variable_nodes[vq] = vid
                self._add_edge(cls_id, vid, "DEFINES", {
                    "file": cls_file, "type": "AST_FIELD", "tool": "language_parser"
                })
                self._add_edge(cls_id, vid, "CONTAINS", {
                    "file": cls_file, "type": "CLASS_CONTAINS_FIELD", "tool": "language_parser"
                }, confidence=1.0)

        # 4b-ii. Nested Class Containment Detection (line-range containment in same file)
        all_cls_recs = parse_results.get("all_classes", [])
        for outer in all_cls_recs:
            o_file = outer.get("file", "").replace("\\", "/")
            o_name = outer.get("name", "")
            o_start = outer.get("line_start")
            o_end = outer.get("line_end")
            o_id = f"CLASS:{o_file}::{o_name}"
            if not self.graph.has_node(o_id) or not o_start or not o_end:
                continue
            for inner in all_cls_recs:
                if inner is outer:
                    continue
                i_file = inner.get("file", "").replace("\\", "/")
                if i_file != o_file:
                    continue
                i_start = inner.get("line_start")
                i_end = inner.get("line_end")
                i_name = inner.get("name", "")
                i_id = f"CLASS:{i_file}::{i_name}"
                if not self.graph.has_node(i_id) or not i_start or not i_end:
                    continue
                # If inner is strictly inside outer
                if o_start < i_start and i_end <= o_end:
                    self._add_edge(o_id, i_id, "CONTAINS", {
                        "file": o_file,
                        "line_start": i_start,
                        "line_end": i_end,
                        "type": "NESTED_CLASS_CONTAINMENT",
                        "tool": "language_parser",
                    }, confidence=1.0)
                    self._add_edge(o_id, i_id, "DEFINES", {
                        "file": o_file,
                        "line_start": i_start,
                        "line_end": i_end,
                        "type": "NESTED_CLASS_DEFINITION",
                        "tool": "language_parser",
                    }, confidence=1.0)

        # 4c. INHERITS & IMPLEMENTS Edges
        for cls_id, bases in class_inheritance_map.items():
            cls_data = self.graph.nodes.get(cls_id, {})
            cls_file = cls_data.get("file_path", "")

            # INHERITS
            for base in bases:
                base_name = base.split(".")[-1] if "." in base else base
                target_base_id = class_nodes.get(f"{cls_file}::{base_name}") or class_nodes.get(base_name)
                if target_base_id and target_base_id != cls_id:
                    self._add_edge(cls_id, target_base_id, "INHERITS", {
                        "file": cls_file,
                        "line_start": cls_data.get("line_start"),
                        "type": "AST_INHERITANCE",
                        "tool": "language_parser",
                    })

                    # OVERRIDES detection
                    child_methods = class_method_names.get(cls_id, {})
                    parent_methods = class_method_names.get(target_base_id, {})
                    for mname, child_mid in child_methods.items():
                        if mname in parent_methods and mname not in {"__init__", "constructor"}:
                            self._add_edge(child_mid, parent_methods[mname], "OVERRIDES", {
                                "file": cls_file,
                                "type": "AST_OVERRIDE",
                                "tool": "language_parser",
                            })

            # IMPLEMENTS (from implements list or interface matches)
            implements_list = cls_data.get("properties", {}).get("implements", [])
            for iface_ref in implements_list:
                iface_name = iface_ref.split(".")[-1] if "." in iface_ref else iface_ref
                target_iface_id = interface_nodes.get(f"{cls_file}::{iface_name}") or interface_nodes.get(iface_name)
                if target_iface_id:
                    self._add_edge(cls_id, target_iface_id, "IMPLEMENTS", {
                        "file": cls_file,
                        "line_start": cls_data.get("line_start"),
                        "type": "AST_IMPLEMENTATION",
                        "tool": "language_parser",
                    })

        # ── Step 5: Standalone Functions & Procedures ─────────────────────────
        for fn in parse_results.get("all_functions", []):
            # Skip if this function is already captured as a class method
            if fn.get("class_name"):
                continue

            fn_file = fn.get("file", "").replace("\\", "/")
            fn_name = fn.get("name", "unknown_function")
            fq = f"{fn_file}::{fn_name}"
            fid = f"FUNCTION:{fq}"

            self._add_node(
                node_id=fid,
                node_type="FUNCTION",
                label=fn_name,
                qualified_name=fq,
                file_path=fn_file,
                line_start=fn.get("line_start"),
                line_end=fn.get("line_end"),
                language=fn.get("language"),
                properties={
                    "parameters": fn.get("parameters", []),
                    "return_type": fn.get("return_type"),
                    "decorators": fn.get("decorators", []),
                    "docstring": fn.get("docstring"),
                    "is_async": fn.get("is_async", False),
                    "complexity": fn.get("complexity_indicator", "LOW"),
                },
            )
            function_nodes[fq] = fid
            if fn_name not in function_nodes:
                function_nodes[fn_name] = fid

            if fn_file in file_nodes:
                self._add_edge(file_nodes[fn_file], fid, "DEFINES", {
                    "file": fn_file,
                    "line_start": fn.get("line_start"),
                    "line_end": fn.get("line_end"),
                    "type": "AST_FUNCTION",
                    "tool": "language_parser",
                })
                self._add_edge(file_nodes[fn_file], fid, "CONTAINS", {
                    "file": fn_file,
                    "type": "AST_FUNCTION",
                    "tool": "language_parser",
                })

        # ── Step 6: Global & Module Variables ─────────────────────────────────
        for var in parse_results.get("all_variables", []):
            var_name = var.get("name") if isinstance(var, dict) else str(var)
            var_file = var.get("file", "").replace("\\", "/") if isinstance(var, dict) else ""
            if not var_name:
                continue

            vq = f"{var_file}::global::{var_name}"
            vid = f"VARIABLE:{vq}"
            self._add_node(
                node_id=vid,
                node_type="VARIABLE",
                label=var_name,
                qualified_name=vq,
                file_path=var_file,
                properties={"scope": "global"},
            )
            variable_nodes[vq] = vid

            if var_file in file_nodes:
                self._add_edge(file_nodes[var_file], vid, "DECLARES", {
                    "file": var_file,
                    "type": "AST_GLOBAL_VAR",
                    "tool": "language_parser",
                })

        # ── Step 7: Multi-Language Import Resolution & Dependency Graph ───────
        import_graph: Dict[str, List[str]] = defaultdict(list)
        imports_by_file: Dict[str, Dict[str, str]] = defaultdict(dict)  # file -> {symbol_or_module: target_file}
        import_aliases_by_file: Dict[str, Dict[str, str]] = defaultdict(dict)  # file -> {alias: original_symbol}

        import_analysis = parse_results.get("import_analysis")
        if import_analysis and "imports" in import_analysis:
            for rec in import_analysis["imports"]:
                source_file = rec.get("source_file", "").replace("\\", "/")
                if not source_file or source_file not in file_nodes:
                    continue

                source_id = file_nodes[source_file]
                target_path = rec.get("resolved_target")
                category = rec.get("dependency_category")
                module = rec.get("imported_module", "")
                symbol = rec.get("imported_symbol")
                line_num = rec.get("line_number")
                alias = rec.get("alias")

                if category == "INTERNAL" and target_path and target_path in file_nodes:
                    target_id = file_nodes[target_path]
                    self._add_edge(source_id, target_id, "IMPORTS", {
                        "file": source_file,
                        "line_start": line_num,
                        "type": "IMPORT",
                        "tool": "import_analyzer",
                        "module": module,
                        "symbol": symbol,
                        "category": "INTERNAL",
                    })
                    self._add_edge(source_id, target_id, "DEPENDS_ON", {
                        "file": source_file,
                        "line_start": line_num,
                        "type": "DEPENDENCY",
                        "tool": "import_analyzer",
                        "module": module,
                        "category": "INTERNAL",
                    })
                    import_graph[source_file].append(target_path)
                    if symbol:
                        imports_by_file[source_file][symbol] = target_path
                    if alias:
                        imports_by_file[source_file][alias] = target_path
                        if symbol:
                            import_aliases_by_file[source_file][alias] = symbol
                        elif module:
                            import_aliases_by_file[source_file][alias] = module.split(".")[-1]
                    if module:
                        imports_by_file[source_file][module.split(".")[-1]] = target_path

                elif category == "EXTERNAL":
                    ext_name = module.split(".")[0].strip() if module else "pkg"
                    dep_node_id = f"DEPENDENCY:{ext_name}"
                    self._add_node(
                        node_id=dep_node_id,
                        node_type="DEPENDENCY",
                        label=ext_name,
                        properties={"type": "import", "ecosystem": "External Package", "category": "EXTERNAL"},
                    )
                    self._add_edge(source_id, dep_node_id, "DEPENDS_ON", {
                        "file": source_file,
                        "line_start": line_num,
                        "type": "DEPENDENCY",
                        "tool": "import_analyzer",
                        "module": module,
                        "category": "EXTERNAL",
                    })
        else:
            for imp in parse_results.get("all_imports", []):
                source_file = imp.get("file", "").replace("\\", "/")
                if not source_file or source_file not in file_nodes:
                    continue

                source_id = file_nodes[source_file]
                module = imp.get("module", "")
                target_path = self._resolve_import_to_file(
                    module, source_file, list(file_nodes.keys()),
                    is_relative=imp.get("is_relative", False),
                    level=imp.get("level", 0),
                )

                # Record import symbol mapping for call resolution
                import_sym = imp.get("name") or (module.split(".")[-1] if module else None)
                if import_sym and target_path:
                    imports_by_file[source_file][import_sym] = target_path
                if imp.get("alias") and target_path:
                    imports_by_file[source_file][imp["alias"]] = target_path
                    if import_sym:
                        import_aliases_by_file[source_file][imp["alias"]] = import_sym
                if module and target_path:
                    imports_by_file[source_file][module.split(".")[-1]] = target_path

                if target_path and target_path in file_nodes:
                    target_id = file_nodes[target_path]
                    self._add_edge(source_id, target_id, "IMPORTS", {
                        "file": source_file,
                        "line_start": imp.get("line"),
                        "type": "IMPORT",
                        "tool": "language_parser",
                        "module": module,
                    })
                    import_graph[source_file].append(target_path)

        # ── Step 8: Multi-Language Call Graph with Ambiguity Resolution ────────
        call_stats = self._build_call_graph_with_ambiguity(
            all_functions=parse_results.get("all_functions", []),
            all_classes=parse_results.get("all_classes", []),
            all_calls=parse_results.get("all_calls", []),
            file_nodes=file_nodes,
            imports_by_file=imports_by_file,
            all_dependencies=parse_results.get("all_dependencies", []),
            import_aliases_by_file=import_aliases_by_file,
        )

        # ── Step 9: Web API Endpoints ─────────────────────────────────────────
        api_nodes_count = 0
        for api in parse_results.get("all_apis", []):
            api_file = api.get("file_path", "").replace("\\", "/")
            method = api.get("method", "GET").upper()
            route_path = api.get("path", "/")
            api_id = api.get("id") or f"API:{api_file}::{method}:{route_path}"

            self._add_node(
                node_id=api_id,
                node_type="API",
                label=f"{method} {route_path}",
                qualified_name=f"{api_file}::{route_path}",
                file_path=api_file,
                line_start=api.get("line_start"),
                line_end=api.get("line_end"),
                properties={
                    "method": method,
                    "path": route_path,
                    "handler": api.get("handler"),
                    "framework": api.get("framework"),
                    "docstring": api.get("docstring"),
                },
            )
            api_nodes_count += 1

            # Connect API to handler function
            handler_name = api.get("handler")
            handler_key = f"{api_file}::{handler_name}" if handler_name else None
            handler_id = function_nodes.get(handler_key) or (function_nodes.get(handler_name) if handler_name else None)

            if handler_id:
                self._add_edge(api_id, handler_id, "CONNECTS_TO", {
                    "file": api_file,
                    "line_start": api.get("line_start"),
                    "type": "FRAMEWORK_ROUTE",
                    "tool": "api_extractor",
                })
                self._add_edge(handler_id, api_id, "DEFINES", {
                    "file": api_file,
                    "line_start": api.get("line_start"),
                    "type": "FRAMEWORK_ROUTE",
                    "tool": "api_extractor",
                })
            elif api_file in file_nodes:
                self._add_edge(file_nodes[api_file], api_id, "DEFINES", {
                    "file": api_file,
                    "line_start": api.get("line_start"),
                    "type": "FRAMEWORK_ROUTE",
                    "tool": "api_extractor",
                })

        # ── Step 10: Dependencies (External Packages) ─────────────────────────
        dep_nodes_count = 0
        for dep in parse_results.get("all_dependencies", []):
            dep_name = dep.get("name", "unknown_dep")
            dep_id = f"DEPENDENCY:{dep_name}"
            dep_file = dep.get("source_file", "").replace("\\", "/")

            self._add_node(
                node_id=dep_id,
                node_type="DEPENDENCY",
                label=dep_name,
                qualified_name=f"{dep_name}@{dep.get('version', 'any')}",
                file_path=dep_file,
                properties={
                    "name": dep_name,
                    "version": dep.get("version"),
                    "ecosystem": dep.get("ecosystem"),
                    "type": dep.get("type"),
                },
            )
            dep_nodes_count += 1

            self._add_edge(project_node_id, dep_id, "DEPENDS_ON", {
                "file": dep_file,
                "type": "DEPENDENCY_MANIFEST",
                "tool": "dependency_extractor",
            })
            if dep_file and dep_file in file_nodes:
                self._add_edge(file_nodes[dep_file], dep_id, "DEPENDS_ON", {
                    "file": dep_file,
                    "type": "DEPENDENCY_MANIFEST",
                    "tool": "dependency_extractor",
                })

        # ── Step 11: Compute Statistics & Validate Integrity ──────────────────
        stats = {
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "directories": len(dir_nodes),
            "files": len(file_nodes),
            "modules": len(module_nodes),
            "packages": len(package_nodes),
            "classes": len([n for n, d in self.graph.nodes(data=True) if d.get("node_type") == "CLASS"]),
            "interfaces": len([n for n, d in self.graph.nodes(data=True) if d.get("node_type") == "INTERFACE"]),
            "functions": len([n for n, d in self.graph.nodes(data=True) if d.get("node_type") in ("FUNCTION", "METHOD")]),
            "variables": len([n for n, d in self.graph.nodes(data=True) if d.get("node_type") == "VARIABLE"]),
            "database_entities": len(db_entity_nodes),
            "apis": api_nodes_count,
            "dependencies": dep_nodes_count,
            "call_edges": call_stats["resolved_calls"],
            "ambiguous_call_edges": call_stats["ambiguous_calls"],
            "unresolved_calls_count": len(self.unresolved_calls),
            "import_edges": sum(len(v) for v in import_graph.values()),
        }

        logger.info("Program Knowledge Graph constructed successfully", **stats)
        return {
            "stats": stats,
            "graph_data": self.to_serializable(),
            "integrity": self.validate_graph_integrity(),
        }

    def _build_call_graph_with_ambiguity(
        self,
        all_functions: List[Dict[str, Any]],
        all_classes: List[Dict[str, Any]],
        all_calls: List[Dict[str, Any]],
        file_nodes: Dict[str, str],
        imports_by_file: Dict[str, Dict[str, str]],
        all_dependencies: Optional[List[Dict[str, Any]]] = None,
        import_aliases_by_file: Optional[Dict[str, Dict[str, str]]] = None,
    ) -> Dict[str, int]:
        """
        Build CALLS edges with honest evidence-linked resolution:
          - RESOLVED (conf 1.0): same-file function/method definition
          - RESOLVED (conf 0.9): imported symbol matched to target file
          - RESOLVED (conf 0.8): unique matching symbol project-wide
          - CONFIRMED_EXTERNAL (conf 0.85): external package dependency match
          - BUILTIN (conf 0.2): recognized runtime/standard library built-in
          - AMBIGUOUS (conf 0.5): multiple project-wide candidates, candidate IDs preserved
          - UNRESOLVED (conf 0.0): callee not found in project (unknown target)
        """
        resolved_count = 0
        ambiguous_count = 0
        unresolved_count = 0

        declared_deps = {d.get("name", "").lower() for d in (all_dependencies or []) if d.get("name")}

        KNOWN_BUILTINS = {
            # C/C++ libc / stdlib
            "printf", "fprintf", "sprintf", "snprintf", "scanf", "sscanf", "puts", "putchar",
            "malloc", "calloc", "realloc", "free", "memcpy", "memset", "memmove", "memcmp",
            "strlen", "strcpy", "strncpy", "strcat", "strncat", "strcmp", "strncmp", "strchr",
            "exit", "abort", "atexit", "sin", "cos", "tan", "asin", "acos", "atan", "atan2",
            "sqrt", "pow", "exp", "log", "log10", "ceil", "floor", "fabs", "abs", "assert",
            # Python built-ins
            "print", "len", "range", "open", "isinstance", "issubclass", "enumerate", "zip",
            "map", "filter", "str", "int", "float", "bool", "list", "dict", "set", "tuple",
            "min", "max", "sum", "round", "any", "all", "repr", "getattr", "setattr", "hasattr",
            "type", "id", "hash", "callable", "iter", "next",
            # JavaScript / TypeScript / Node built-ins
            "Math.sin", "Math.cos", "Math.tan", "Math.sqrt", "Math.pow", "Math.max", "Math.min",
            "Math.floor", "Math.ceil", "Math.round", "Math.abs", "Math.random",
            "console.log", "console.error", "console.warn", "console.info", "console.debug",
            "parseInt", "parseFloat", "isNaN", "isFinite", "encodeURI", "decodeURI",
            "JSON.stringify", "JSON.parse", "fetch", "setTimeout", "clearTimeout",
            "setInterval", "clearInterval", "Object.keys", "Object.values", "Object.entries",
            "Array.isArray",
            # Java built-ins
            "System.out.println", "System.out.print", "System.err.println",
            "String.format", "String.valueOf", "Arrays.asList",
        }

        # Build symbol indexes
        # 1. file_classes: file -> {class_name: node_id}
        file_classes: Dict[str, Dict[str, str]] = defaultdict(dict)
        # 2. project_classes: class_name -> List[node_id]
        project_classes: Dict[str, List[str]] = defaultdict(list)
        # 3. class_constructors: class_id -> constructor_method_id
        class_constructors: Dict[str, str] = {}
        # 4. class_methods_map: class_id -> {method_name: method_id}
        class_methods_map: Dict[str, Dict[str, str]] = defaultdict(dict)
        # 5. file_symbols: file -> {symbol_name: node_id}
        file_symbols: Dict[str, Dict[str, str]] = defaultdict(dict)
        # 6. project_symbols: symbol_name -> List[node_id]
        project_symbols: Dict[str, List[str]] = defaultdict(list)
        # 7. function_line_ranges: file -> List[(start, end, node_id)]
        function_line_ranges: Dict[str, List[Tuple[int, int, str]]] = defaultdict(list)

        # Index classes first
        for cls in all_classes:
            cls_file = cls.get("file", "").replace("\\", "/")
            cls_name = cls.get("name", "")
            if not cls_name:
                continue
            cls_id = f"CLASS:{cls_file}::{cls_name}"
            if not self.graph.has_node(cls_id):
                if self.graph.has_node(f"INTERFACE:{cls_file}::{cls_name}"):
                    cls_id = f"INTERFACE:{cls_file}::{cls_name}"
                elif self.graph.has_node(f"MODULE:{cls_file}::{cls_name}"):
                    cls_id = f"MODULE:{cls_file}::{cls_name}"

            if self.graph.has_node(cls_id):
                file_classes[cls_file][cls_name] = cls_id
                project_classes[cls_name].append(cls_id)
                file_symbols[cls_file][cls_name] = cls_id
                project_symbols[cls_name].append(cls_id)

                for m in cls.get("methods", []):
                    mname = m.get("name", "")
                    if not mname:
                        continue
                    mq = f"{cls_file}::{cls_name}.{mname}"
                    mid = f"METHOD:{mq}"
                    if self.graph.has_node(mid):
                        class_methods_map[cls_id][mname] = mid
                        is_ctor = (
                            m.get("is_constructor")
                            or mname in {"__init__", "__new__", "constructor"}
                            or mname == cls_name
                        )
                        if is_ctor and cls_id not in class_constructors:
                            class_constructors[cls_id] = mid

        # Index standalone functions
        for fn in all_functions:
            fn_file = fn.get("file", "").replace("\\", "/")
            fn_name = fn.get("name", "")
            if not fn_name:
                continue
            fq = f"{fn_file}::{fn_name}"
            node_id = f"FUNCTION:{fq}"
            if self.graph.has_node(node_id):
                file_symbols[fn_file][fn_name] = node_id
                project_symbols[fn_name].append(node_id)
                start = fn.get("line_start") or 1
                end = fn.get("line_end") or start + 20
                function_line_ranges[fn_file].append((start, end, node_id))

        # Index class methods
        for cls in all_classes:
            cls_file = cls.get("file", "").replace("\\", "/")
            cls_name = cls.get("name", "")
            for m in cls.get("methods", []):
                mname = m.get("name", "")
                if not mname:
                    continue
                mq = f"{cls_file}::{cls_name}.{mname}"
                mid = f"METHOD:{mq}"
                if self.graph.has_node(mid):
                    file_symbols[cls_file][mname] = mid
                    file_symbols[cls_file][f"{cls_name}.{mname}"] = mid
                    project_symbols[mname].append(mid)
                    project_symbols[f"{cls_name}.{mname}"].append(mid)
                    start = m.get("line_start") or 1
                    end = m.get("line_end") or start + 15
                    function_line_ranges[cls_file].append((start, end, mid))

        # Helper to find caller node from file and line number
        def find_caller_node(file_path: str, line_no: Optional[int]) -> Optional[str]:
            if not line_no:
                return None
            for start, end, node_id in function_line_ranges.get(file_path, []):
                if start <= line_no <= end:
                    return node_id
            return None

        # Collect all caller-callee invocation pairs
        call_invocations: List[Dict[str, Any]] = []

        # From functions local_calls
        for fn in all_functions:
            fn_file = fn.get("file", "").replace("\\", "/")
            caller_id = f"FUNCTION:{fn_file}::{fn.get('name')}"
            for c in fn.get("local_calls", []) or fn.get("calls", []):
                call_invocations.append({
                    "caller_id": caller_id if self.graph.has_node(caller_id) else None,
                    "caller_file": fn_file,
                    "callee_name": c.get("name"),
                    "line": c.get("line"),
                })

        # From class methods local_calls
        for cls in all_classes:
            cls_file = cls.get("file", "").replace("\\", "/")
            cls_name = cls.get("name", "")
            for m in cls.get("methods", []):
                caller_id = f"METHOD:{cls_file}::{cls_name}.{m.get('name')}"
                for c in m.get("local_calls", []) or m.get("calls", []):
                    call_invocations.append({
                        "caller_id": caller_id if self.graph.has_node(caller_id) else None,
                        "caller_file": cls_file,
                        "callee_name": c.get("name"),
                        "line": c.get("line"),
                    })

        # From repository-level calls (attributed by line range)
        for c in all_calls:
            c_file = c.get("file", "").replace("\\", "/")
            c_line = c.get("line")
            caller_id = find_caller_node(c_file, c_line)
            call_invocations.append({
                "caller_id": caller_id,
                "caller_file": c_file,
                "callee_name": c.get("name"),
                "line": c_line,
            })

        # Process each call invocation
        seen_calls: Set[Tuple[str, str, int]] = set()

        for inv in call_invocations:
            caller_id = inv.get("caller_id")
            caller_file = inv.get("caller_file", "")
            callee_raw = inv.get("callee_name")
            line = inv.get("line") or 1

            if not callee_raw or not caller_file:
                continue

            clean_callee = callee_raw
            if clean_callee.startswith("new "):
                clean_callee = clean_callee[4:].strip()

            callee_name = clean_callee.split(".")[-1] if "." in clean_callee else clean_callee

            # Skip common keywords or self references
            if callee_name in {"super", "this", "self", "if", "while", "for", "switch", "catch", "return"}:
                continue

            call_signature = (caller_id or caller_file, callee_name, line)
            if call_signature in seen_calls:
                continue
            seen_calls.add(call_signature)

            # Fallback caller: file node if not inside a known function
            actual_caller_id = caller_id or file_nodes.get(caller_file)
            if not actual_caller_id or not self.graph.has_node(actual_caller_id):
                continue

            def _connect_instantiation(cls_target_id: str, reason: str, conf: float, imported_file: Optional[str] = None):
                nonlocal resolved_count
                inst_props = {
                    "resolution_status": "RESOLVED",
                    "resolution_reason": reason,
                    "callee_name": callee_raw,
                    "target_class_id": cls_target_id,
                }
                if imported_file:
                    inst_props["imported_file"] = imported_file
                self._add_edge(actual_caller_id, cls_target_id, "INSTANTIATES", {
                    "file": caller_file,
                    "line_start": line,
                    "type": "OBJECT_INSTANTIATION",
                    "tool": "static_analyzer",
                }, confidence=conf, properties=inst_props)

                ctor_mid = class_constructors.get(cls_target_id)
                call_target = ctor_mid or cls_target_id
                call_props = {
                    "resolution_status": "RESOLVED",
                    "resolution_reason": reason,
                    "callee_name": callee_raw,
                    "is_instantiation": True,
                    "target_class_id": cls_target_id,
                }
                if ctor_mid:
                    call_props["constructor_id"] = ctor_mid
                if imported_file:
                    call_props["imported_file"] = imported_file
                self._add_edge(actual_caller_id, call_target, "CALLS", {
                    "file": caller_file,
                    "line_start": line,
                    "type": "CONSTRUCTOR_CALL" if ctor_mid else "CLASS_INSTANTIATION",
                    "tool": "static_analyzer",
                }, confidence=conf, properties=call_props)
                resolved_count += 1

            # 1. Local resolution (Same File Class Instantiation)
            if callee_name in file_classes.get(caller_file, {}):
                cls_id = file_classes[caller_file][callee_name]
                if cls_id != actual_caller_id:
                    _connect_instantiation(cls_id, "SAME_FILE_CLASS_INSTANTIATION", 1.0)
                    continue

            # 2. Imported Class Instantiation
            lookup_sym = (import_aliases_by_file or {}).get(caller_file, {}).get(callee_name, callee_name)
            imported_target_file = imports_by_file.get(caller_file, {}).get(callee_name) or imports_by_file.get(caller_file, {}).get(lookup_sym)
            if not imported_target_file and "." in clean_callee:
                prefix = clean_callee.split(".")[0]
                lookup_prefix = (import_aliases_by_file or {}).get(caller_file, {}).get(prefix, prefix)
                imported_target_file = imports_by_file.get(caller_file, {}).get(prefix) or imports_by_file.get(caller_file, {}).get(lookup_prefix)

            if imported_target_file:
                target_cls_name = lookup_sym if lookup_sym in file_classes.get(imported_target_file, {}) else callee_name
                if target_cls_name in file_classes.get(imported_target_file, {}):
                    cls_id = file_classes[imported_target_file][target_cls_name]
                    if cls_id != actual_caller_id:
                        _connect_instantiation(cls_id, "IMPORT_RESOLVED_CLASS_INSTANTIATION", 0.95, imported_file=imported_target_file)
                        continue

            # 3. Qualified Class Method Match (e.g. ClassName.methodName)
            if "." in clean_callee:
                parts = clean_callee.split(".")
                prefix = parts[0]
                method_or_sym = parts[-1]
                lookup_prefix = (import_aliases_by_file or {}).get(caller_file, {}).get(prefix, prefix)
                matched_cls = file_classes.get(caller_file, {}).get(prefix) or file_classes.get(caller_file, {}).get(lookup_prefix)
                if not matched_cls and caller_file in imports_by_file:
                    imp_f = imports_by_file[caller_file].get(prefix) or imports_by_file[caller_file].get(lookup_prefix)
                    if imp_f:
                        matched_cls = file_classes.get(imp_f, {}).get(prefix) or file_classes.get(imp_f, {}).get(lookup_prefix)
                if not matched_cls and prefix in project_classes and len(project_classes[prefix]) == 1:
                    matched_cls = project_classes[prefix][0]
                elif not matched_cls and lookup_prefix in project_classes and len(project_classes[lookup_prefix]) == 1:
                    matched_cls = project_classes[lookup_prefix][0]

                if matched_cls and method_or_sym in class_methods_map.get(matched_cls, {}):
                    target_mid = class_methods_map[matched_cls][method_or_sym]
                    if target_mid != actual_caller_id:
                        self._add_edge(actual_caller_id, target_mid, "CALLS", {
                            "file": caller_file,
                            "line_start": line,
                            "type": "CALL",
                            "tool": "static_analyzer",
                        }, confidence=0.95, properties={
                            "resolution_status": "RESOLVED",
                            "resolution_reason": "QUALIFIED_CLASS_METHOD_MATCH",
                            "callee_name": callee_raw,
                            "target_class_id": matched_cls,
                        })
                        resolved_count += 1
                        continue

            # 4. Local resolution (Same File Function/Method)
            if callee_name in file_symbols.get(caller_file, {}):
                target_id = file_symbols[caller_file][callee_name]
                if target_id != actual_caller_id:
                    if target_id.startswith("CLASS:"):
                        _connect_instantiation(target_id, "SAME_FILE_MATCH", 1.0)
                    else:
                        self._add_edge(actual_caller_id, target_id, "CALLS", {
                            "file": caller_file,
                            "line_start": line,
                            "type": "CALL",
                            "tool": "static_analyzer",
                        }, confidence=1.0, properties={
                            "resolution_status": "RESOLVED",
                            "resolution_reason": "SAME_FILE_MATCH",
                            "callee_name": callee_raw,
                        })
                        resolved_count += 1
                    continue
                elif target_id == actual_caller_id:
                    self._add_edge(actual_caller_id, actual_caller_id, "CALLS", {
                        "file": caller_file,
                        "line_start": line,
                        "type": "RECURSIVE_CALL",
                        "tool": "static_analyzer",
                    }, confidence=1.0, properties={
                        "resolution_status": "RESOLVED",
                        "resolution_reason": "RECURSIVE_SELF_CALL",
                        "callee_name": callee_raw,
                        "is_recursive": True,
                    })
                    resolved_count += 1
                    continue

            # 5. Imported Symbol resolution (Function or Method)
            if imported_target_file:
                target_sym_name = lookup_sym if lookup_sym in file_symbols.get(imported_target_file, {}) else callee_name
                if target_sym_name in file_symbols.get(imported_target_file, {}):
                    target_id = file_symbols[imported_target_file][target_sym_name]
                    if target_id != actual_caller_id:
                        if target_id.startswith("CLASS:"):
                            _connect_instantiation(target_id, "IMPORT_RESOLVED", 0.9, imported_file=imported_target_file)
                        else:
                            self._add_edge(actual_caller_id, target_id, "CALLS", {
                                "file": caller_file,
                                "line_start": line,
                                "type": "CALL",
                                "tool": "static_analyzer",
                            }, confidence=0.9, properties={
                                "resolution_status": "RESOLVED",
                                "resolution_reason": "IMPORT_RESOLVED",
                                "imported_file": imported_target_file,
                                "callee_name": callee_raw,
                            })
                            resolved_count += 1
                        continue

            # 6. Unique Project-Wide Class Match
            if callee_name in project_classes and len(project_classes[callee_name]) == 1:
                target_cls = project_classes[callee_name][0]
                if target_cls != actual_caller_id:
                    _connect_instantiation(target_cls, "UNIQUE_PROJECT_CLASS_MATCH", 0.85)
                    continue

            # 7. Project-wide candidates (Functions/Methods)
            candidates = [c for c in project_symbols.get(callee_name, []) if c != actual_caller_id]

            if len(candidates) == 1:
                target_id = candidates[0]
                if target_id.startswith("CLASS:"):
                    _connect_instantiation(target_id, "UNIQUE_PROJECT_MATCH", 0.8)
                else:
                    self._add_edge(actual_caller_id, target_id, "CALLS", {
                        "file": caller_file,
                        "line_start": line,
                        "type": "CALL",
                        "tool": "static_analyzer",
                    }, confidence=0.8, properties={
                        "resolution_status": "RESOLVED",
                        "resolution_reason": "UNIQUE_PROJECT_MATCH",
                        "callee_name": callee_raw,
                    })
                    resolved_count += 1
                continue
            elif len(candidates) > 1:
                # Ambiguous match — connect to all matching candidates with confidence 0.5, preserving candidates list
                for target_id in candidates:
                    if target_id.startswith("CLASS:"):
                        _connect_instantiation(target_id, "MULTIPLE_CANDIDATES", 0.5)
                    else:
                        self._add_edge(actual_caller_id, target_id, "CALLS", {
                            "file": caller_file,
                            "line_start": line,
                            "type": "CALL",
                            "tool": "static_analyzer",
                        }, confidence=0.5, properties={
                            "resolution_status": "AMBIGUOUS",
                            "resolution_reason": "MULTIPLE_CANDIDATES",
                            "candidates": candidates,
                            "candidate_count": len(candidates),
                            "callee_name": callee_raw,
                        })
                ambiguous_count += 1
                self.unresolved_calls.append({
                    "caller_id": actual_caller_id,
                    "caller_file": caller_file,
                    "callee_name": callee_raw,
                    "line": line,
                    "status": "AMBIGUOUS",
                    "candidates": candidates,
                })
                continue
            else:
                # 8. Check whether callee is an internal entity that was self-filtered, a recognized standard builtin, confirmed external dependency, or unresolved
                if callee_name in project_symbols or callee_name in project_classes:
                    continue

                callee_root = callee_raw.split(".")[0].lower() if "." in callee_raw else callee_raw.lower()
                is_builtin = (callee_raw in KNOWN_BUILTINS) or (callee_name in KNOWN_BUILTINS)
                is_confirmed_ext = (
                    callee_root in declared_deps
                    or callee_name.lower() in declared_deps
                    or any(dep in caller_file.lower() for dep in declared_deps)
                    or (callee_name in imports_by_file.get(caller_file, {}))
                )

                if is_builtin:
                    resolution_status = "BUILTIN"
                    resolution_reason = "RUNTIME_BUILTIN"
                    edge_conf = 0.2
                    ext_id = f"DEPENDENCY:builtin::{callee_raw}"
                    node_props = {"is_builtin": True, "callee": callee_raw, "callee_name": callee_name, "category": "builtin"}
                elif is_confirmed_ext:
                    resolution_status = "CONFIRMED_EXTERNAL"
                    resolution_reason = "EXTERNAL_DEPENDENCY_MATCH"
                    edge_conf = 0.85
                    ext_id = f"DEPENDENCY:{callee_raw}"
                    node_props = {"is_external": True, "callee": callee_raw, "callee_name": callee_name, "category": "external"}
                else:
                    resolution_status = "UNRESOLVED"
                    resolution_reason = "UNRESOLVED_CALL"
                    edge_conf = 0.0
                    ext_id = f"DEPENDENCY:external::{callee_raw}"
                    node_props = {"is_unresolved": True, "callee": callee_raw, "callee_name": callee_name, "category": "unresolved"}

                # Create external dependency node if not present
                if not self.graph.has_node(ext_id):
                    self._add_node(
                        node_id=ext_id,
                        node_type="DEPENDENCY",
                        label=callee_name,
                        qualified_name=callee_raw,
                        properties=node_props,
                    )

                self._add_edge(actual_caller_id, ext_id, "CALLS", {
                    "file": caller_file,
                    "line_start": line,
                    "type": "CALL",
                    "tool": "static_analyzer",
                }, confidence=edge_conf, properties={
                    "resolution_status": resolution_status,
                    "resolution_reason": resolution_reason,
                    "callee_name": callee_raw,
                    "callee_short_name": callee_name,
                    "caller_file": caller_file,
                })
                unresolved_count += 1
                self.unresolved_calls.append({
                    "caller_id": actual_caller_id,
                    "caller_file": caller_file,
                    "callee_name": callee_raw,
                    "line": line,
                    "status": resolution_status,
                    "candidates": [],
                })

        return {
            "resolved_calls": resolved_count,
            "ambiguous_calls": ambiguous_count,
            "unresolved_calls": unresolved_count,
        }

    def _resolve_import_to_file(
        self,
        module: str,
        source_file: str,
        all_files: List[str],
        is_relative: bool = False,
        level: int = 0,
    ) -> Optional[str]:
        """Try to resolve an import module string to an actual repository file path."""
        if not module:
            return None

        # Python: relative imports
        if is_relative and level > 0:
            source_parts = source_file.replace("\\", "/").split("/")
            base_parts = source_parts[:-level]
            module_parts = module.split(".")
            candidate_parts = base_parts + module_parts
            for ext in [".py", "/__init__.py"]:
                candidate = "/".join(candidate_parts) + ext
                if candidate in all_files:
                    return candidate

        # Relative paths with ./ or ../ (JS/TS, C/C++)
        if module.startswith("."):
            source_parts = source_file.replace("\\", "/").split("/")
            source_dir = "/".join(source_parts[:-1]) if len(source_parts) > 1 else ""
            clean_mod = module
            while clean_mod.startswith("../"):
                source_dir = "/".join(source_dir.split("/")[:-1]) if "/" in source_dir else ""
                clean_mod = clean_mod[3:]
            if clean_mod.startswith("./"):
                clean_mod = clean_mod[2:]

            combined = f"{source_dir}/{clean_mod}" if source_dir else clean_mod
            for ext in ["", ".ts", ".js", ".tsx", ".jsx", ".h", ".hpp", ".c", ".cpp"]:
                cand = combined + ext
                if cand in all_files:
                    return cand

        # Absolute import / dotted notation
        module_path = module.replace(".", "/")
        for ext in [".py", ".js", ".ts", ".jsx", ".tsx", ".java", ".ads", ".adb", ".vhd", ".h", ".hpp"]:
            candidate = module_path + ext
            if candidate in all_files:
                return candidate
        # Try as package __init__.py
        candidate = module_path + "/__init__.py"
        if candidate in all_files:
            return candidate

        return None

    def _add_node(
        self,
        node_id: str,
        node_type: str,
        label: str,
        qualified_name: Optional[str] = None,
        file_path: Optional[str] = None,
        line_start: Optional[int] = None,
        line_end: Optional[int] = None,
        language: Optional[str] = None,
        module: Optional[str] = None,
        properties: Optional[Dict[str, Any]] = None,
    ) -> str:
        """Add node to graph ensuring project attribution and schema compliance."""
        self.graph.add_node(
            node_id,
            node_type=node_type,
            label=label,
            qualified_name=qualified_name or node_id,
            file_path=file_path,
            line_start=line_start,
            line_end=line_end,
            language=language,
            module=module,
            properties=properties or {},
            project_id=self.project_id,
        )
        self.node_registry[node_id] = {"label": label, "type": node_type}
        return node_id

    def _add_edge(
        self,
        source_id: str,
        target_id: str,
        rel_type: str,
        evidence: Dict[str, Any],
        confidence: float = 1.0,
        properties: Optional[Dict[str, Any]] = None,
    ):
        """Add directed edge with evidence provenance and optional confidence/metadata."""
        if not self.graph.has_node(source_id) or not self.graph.has_node(target_id):
            return
        if self.graph.has_edge(source_id, target_id, key=rel_type):
            edge_data = self.graph[source_id][target_id][rel_type]
            existing = edge_data.get("evidence", [])
            existing.append(evidence)
            edge_data["evidence"] = existing
            if properties:
                existing_props = edge_data.get("properties", {})
                existing_props.update(properties)
                edge_data["properties"] = existing_props
        else:
            self.graph.add_edge(
                source_id,
                target_id,
                key=rel_type,
                relationship_type=rel_type,
                evidence=[evidence],
                weight=1.0,
                confidence=confidence,
                properties=properties or {},
            )

    def validate_graph_integrity(self) -> Dict[str, Any]:
        """
        Validate graph integrity:
          - Confirms zero dangling edges (source/target exist) and removes any invalid edges
          - Detects orphan nodes (degree == 0)
          - Computes strongly connected components (cycles)
          - Validates project boundary isolation
          - Validates class containment consistency
          - Summarizes edge and node type distributions
        """
        dangling_edges = []
        for src, tgt, key in list(self.graph.edges(keys=True)):
            if not self.graph.has_node(src):
                dangling_edges.append({"edge": f"{src}->{tgt}", "missing": src, "key": key})
                self.graph.remove_edge(src, tgt, key=key)
            elif not self.graph.has_node(tgt):
                dangling_edges.append({"edge": f"{src}->{tgt}", "missing": tgt, "key": key})
                self.graph.remove_edge(src, tgt, key=key)

        # Cross-project leakage check
        foreign_nodes = [
            n for n, d in self.graph.nodes(data=True)
            if d.get("project_id") and d.get("project_id") != self.project_id
        ]

        # Orphan nodes (isolated nodes not connected to anything)
        orphan_nodes = [n for n in self.graph.nodes() if self.graph.degree(n) == 0]

        # Strongly connected components (cycles of length >= 2)
        cycles = []
        try:
            sccs = list(nx.strongly_connected_components(self.graph))
            cycles = [list(c) for c in sccs if len(c) > 1]
        except Exception as e:
            logger.warning("Cycle check error", error=str(e))

        # Containment integrity: Check that methods have an owning class or interface
        methods_without_class = []
        for n, d in self.graph.nodes(data=True):
            if d.get("node_type") == "METHOD":
                has_owner = any(
                    self.graph.nodes[p].get("node_type") in ("CLASS", "INTERFACE", "MODULE")
                    for p in self.graph.predecessors(n)
                )
                if not has_owner:
                    methods_without_class.append(n)

        # Distributions
        node_dist: Dict[str, int] = defaultdict(int)
        for _, data in self.graph.nodes(data=True):
            node_dist[data.get("node_type", "UNKNOWN")] += 1

        edge_dist: Dict[str, int] = defaultdict(int)
        for _, _, key, data in self.graph.edges(keys=True, data=True):
            edge_dist[data.get("relationship_type", key)] += 1

        is_valid = len(dangling_edges) == 0 and len(foreign_nodes) == 0

        diagnostics = []
        if dangling_edges:
            diagnostics.append(f"ERROR: {len(dangling_edges)} dangling edge(s) detected and cleaned.")
        if foreign_nodes:
            diagnostics.append(f"ERROR: {len(foreign_nodes)} nodes with mismatched project_id detected.")
        if cycles:
            diagnostics.append(f"INFO: {len(cycles)} cyclical component(s) detected (e.g. recursive calls or mutual imports).")
        if orphan_nodes:
            diagnostics.append(f"INFO: {len(orphan_nodes)} orphan node(s) with degree 0.")
        if methods_without_class:
            diagnostics.append(f"WARNING: {len(methods_without_class)} method(s) without owning class.")

        return {
            "is_valid": is_valid,
            "project_id": self.project_id,
            "total_nodes": self.graph.number_of_nodes(),
            "total_edges": self.graph.number_of_edges(),
            "dangling_edges_count": len(dangling_edges),
            "dangling_edges": dangling_edges[:20],
            "foreign_nodes_count": len(foreign_nodes),
            "orphan_nodes_count": len(orphan_nodes),
            "cyclical_components_count": len(cycles),
            "cyclical_components": cycles[:10],
            "methods_without_class_count": len(methods_without_class),
            "node_type_distribution": dict(node_dist),
            "edge_type_distribution": dict(edge_dist),
            "unresolved_calls_count": len(self.unresolved_calls),
            "diagnostics": diagnostics,
        }

    def get_neighborhood(
        self,
        node_id: str,
        depth: int = 1,
        rel_types: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Get ego graph up to `depth` hops around a given node_id."""
        if not self.graph.has_node(node_id):
            return {"nodes": [], "edges": [], "root_node": None}

        visited = set()
        frontier = {node_id}
        result_nodes: Dict[str, Dict[str, Any]] = {}
        result_edges: List[Dict[str, Any]] = []
        seen_edges: Set[Tuple[str, str, str]] = set()

        for _ in range(max(1, min(depth, 5))):
            next_frontier = set()
            for current in frontier:
                if current in visited:
                    continue
                visited.add(current)
                if current in self.graph:
                    result_nodes[current] = {
                        "id": current,
                        **dict(self.graph.nodes[current]),
                    }

                    # Outgoing edges
                    for succ in self.graph.successors(current):
                        for key, edge_data in self.graph[current][succ].items():
                            rtype = edge_data.get("relationship_type", key)
                            if rel_types and rtype not in rel_types:
                                continue
                            next_frontier.add(succ)
                            edge_key = (current, succ, key)
                            if edge_key not in seen_edges:
                                seen_edges.add(edge_key)
                                ev = edge_data.get("evidence", [{}])[0] if edge_data.get("evidence") else {}
                                result_edges.append({
                                    "id": f"{current}__{key}__{succ}",
                                    "source_id": current,
                                    "target_id": succ,
                                    "relationship_type": rtype,
                                    "evidence_file": ev.get("file"),
                                    "evidence_line_start": ev.get("line_start"),
                                    "evidence_line_end": ev.get("line_end"),
                                    "weight": edge_data.get("weight", 1.0),
                                    "confidence": edge_data.get("confidence", 1.0),
                                    "properties": edge_data.get("properties", {}),
                                })

                    # Incoming edges
                    for pred in self.graph.predecessors(current):
                        for key, edge_data in self.graph[pred][current].items():
                            rtype = edge_data.get("relationship_type", key)
                            if rel_types and rtype not in rel_types:
                                continue
                            next_frontier.add(pred)
                            edge_key = (pred, current, key)
                            if edge_key not in seen_edges:
                                seen_edges.add(edge_key)
                                ev = edge_data.get("evidence", [{}])[0] if edge_data.get("evidence") else {}
                                result_edges.append({
                                    "id": f"{pred}__{key}__{current}",
                                    "source_id": pred,
                                    "target_id": current,
                                    "relationship_type": rtype,
                                    "evidence_file": ev.get("file"),
                                    "evidence_line_start": ev.get("line_start"),
                                    "evidence_line_end": ev.get("line_end"),
                                    "weight": edge_data.get("weight", 1.0),
                                    "confidence": edge_data.get("confidence", 1.0),
                                    "properties": edge_data.get("properties", {}),
                                })

            frontier = next_frontier - visited

        # Add remaining frontier node details
        for n in frontier:
            if n in self.graph and n not in result_nodes:
                result_nodes[n] = {"id": n, **dict(self.graph.nodes[n])}

        return {
            "root_node": node_id,
            "depth": depth,
            "nodes": list(result_nodes.values()),
            "edges": result_edges,
        }

    def search_nodes(
        self,
        query: str,
        node_type: Optional[str] = None,
        language: Optional[str] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """Search nodes by query matching label or qualified_name."""
        q = query.lower().strip()
        matches = []
        for n, data in self.graph.nodes(data=True):
            if node_type and data.get("node_type") != node_type:
                continue
            if language and data.get("language") != language:
                continue

            label = (data.get("label") or "").lower()
            qname = (data.get("qualified_name") or "").lower()
            if q in label or q in qname or q in n.lower():
                matches.append({
                    "id": n,
                    "node_type": data.get("node_type"),
                    "label": data.get("label"),
                    "qualified_name": data.get("qualified_name"),
                    "file_path": data.get("file_path"),
                    "line_start": data.get("line_start"),
                    "line_end": data.get("line_end"),
                    "language": data.get("language"),
                    "properties": data.get("properties", {}),
                })
                if len(matches) >= limit:
                    break
        return matches

    def get_unresolved_calls(self) -> List[Dict[str, Any]]:
        """Return ambiguous and unresolved calls with candidates and confidence."""
        return self.unresolved_calls

    def get_call_hierarchy(self, node_id: str) -> Dict[str, Any]:
        """Return incoming (callers) and outgoing (callees) for a function/method node."""
        if not self.graph.has_node(node_id):
            return {"node_id": node_id, "callers": [], "callees": []}

        callers = []
        for pred in self.graph.predecessors(node_id):
            for key, edge in self.graph[pred][node_id].items():
                if edge.get("relationship_type") in ("CALLS", "INSTANTIATES"):
                    callers.append({
                        "caller_id": pred,
                        "caller_label": self.graph.nodes[pred].get("label"),
                        "caller_file": self.graph.nodes[pred].get("file_path"),
                        "relationship_type": edge.get("relationship_type"),
                        "confidence": edge.get("confidence", 1.0),
                        "properties": edge.get("properties", {}),
                    })

        callees = []
        for succ in self.graph.successors(node_id):
            for key, edge in self.graph[node_id][succ].items():
                if edge.get("relationship_type") in ("CALLS", "INSTANTIATES"):
                    callees.append({
                        "callee_id": succ,
                        "callee_label": self.graph.nodes[succ].get("label"),
                        "callee_file": self.graph.nodes[succ].get("file_path"),
                        "relationship_type": edge.get("relationship_type"),
                        "confidence": edge.get("confidence", 1.0),
                        "properties": edge.get("properties", {}),
                    })

        return {
            "node_id": node_id,
            "node_label": self.graph.nodes[node_id].get("label"),
            "callers": callers,
            "callees": callees,
        }

    def to_serializable(self) -> Dict[str, Any]:
        """Convert graph to JSON-serializable format for API responses."""
        nodes = []
        for node_id, data in self.graph.nodes(data=True):
            nodes.append({
                "id": node_id,
                "node_type": data.get("node_type"),
                "label": data.get("label"),
                "qualified_name": data.get("qualified_name"),
                "file_path": data.get("file_path"),
                "line_start": data.get("line_start"),
                "line_end": data.get("line_end"),
                "language": data.get("language"),
                "module": data.get("module"),
                "properties": data.get("properties", {}),
            })

        edges = []
        for src, tgt, key, data in self.graph.edges(keys=True, data=True):
            evidence = data.get("evidence", [])
            first_ev = evidence[0] if evidence else {}
            edges.append({
                "id": f"{src}__{key}__{tgt}",
                "source_id": src,
                "target_id": tgt,
                "relationship_type": data.get("relationship_type", key),
                "evidence_file": first_ev.get("file"),
                "evidence_line_start": first_ev.get("line_start"),
                "evidence_line_end": first_ev.get("line_end"),
                "evidence_type": first_ev.get("type"),
                "evidence_source": first_ev.get("tool"),
                "weight": data.get("weight", 1.0),
                "confidence": data.get("confidence", 1.0),
                "properties": data.get("properties", {}),
                "all_evidence": evidence,
            })

        return {"nodes": nodes, "edges": edges}

    def get_call_graph(self, scope_type: Optional[str] = None) -> Dict[str, Any]:
        """Return only CALLS and INSTANTIATES edges for the call graph view."""
        nodes = {}
        edges = []
        for src, tgt, key, data in self.graph.edges(keys=True, data=True):
            if data.get("relationship_type") not in ("CALLS", "INSTANTIATES"):
                continue
            nodes[src] = dict(self.graph.nodes[src])
            nodes[tgt] = dict(self.graph.nodes[tgt])
            edges.append({
                "source_id": src,
                "target_id": tgt,
                "relationship_type": data.get("relationship_type", key),
                "confidence": data.get("confidence", 1.0),
                "properties": data.get("properties", {}),
                "evidence": data.get("evidence", []),
            })
        return {
            "nodes": list(nodes.values()),
            "edges": edges,
            "node_ids": list(nodes.keys()),
        }

    def get_dependency_graph(self) -> Dict[str, Any]:
        """Return IMPORTS / DEPENDS_ON edges."""
        nodes = {}
        edges = []
        for src, tgt, key, data in self.graph.edges(keys=True, data=True):
            if data.get("relationship_type") not in {"IMPORTS", "DEPENDS_ON"}:
                continue
            nodes[src] = dict(self.graph.nodes[src])
            nodes[tgt] = dict(self.graph.nodes[tgt])
            edges.append({
                "source_id": src,
                "target_id": tgt,
                "relationship_type": data.get("relationship_type", key),
                "evidence": data.get("evidence", []),
            })
        return {"nodes": list(nodes.values()), "edges": edges}

    def get_neighbors(self, node_id: str, depth: int = 1) -> Dict[str, Any]:
        """Backward-compatible alias for get_neighborhood."""
        return self.get_neighborhood(node_id, depth)

    def find_paths(self, source_id: str, target_id: str) -> List[List[str]]:
        """Find all simple paths between two nodes."""
        try:
            paths = list(nx.all_simple_paths(self.graph, source_id, target_id, cutoff=8))
            return paths[:10]
        except (nx.NetworkXNoPath, nx.NodeNotFound):
            return []

    def compute_pagerank(self) -> Dict[str, float]:
        """Compute PageRank for node importance ranking."""
        try:
            return nx.pagerank(self.graph, weight="weight")
        except Exception:
            return {}

    def get_strongly_connected_components(self) -> List[List[str]]:
        """Find strongly connected components (potential cycles)."""
        try:
            sccs = list(nx.strongly_connected_components(self.graph))
            return [list(c) for c in sccs if len(c) > 1]
        except Exception:
            return []
