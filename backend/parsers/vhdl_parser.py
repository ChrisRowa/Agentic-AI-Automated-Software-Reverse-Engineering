"""
VHDL Hardware Description Parser for Reverse Engineering AI Platform.
Extracts: entities, architectures, components, ports, signals, processes,
instances, signal connectivity, libraries, and package uses from VHDL (.vhd, .vhdl).
"""
import re
from pathlib import Path
from typing import Any, Dict, List, Optional
import structlog

logger = structlog.get_logger(__name__)


class VHDLParser:
    """Parser for VHDL hardware description files (.vhd, .vhdl)."""

    def __init__(self, file_path: str, relative_path: str):
        self.file_path = file_path
        self.relative_path = relative_path
        self.content = ""
        self.lines: List[str] = []

    def parse(self) -> Dict[str, Any]:
        """Parse VHDL hardware description into structured entity & architecture records."""
        try:
            p = Path(self.file_path)
            if not p.exists():
                return self._error_result(f"File not found: {self.file_path}")
            self.content = p.read_text(encoding="utf-8", errors="ignore")
            self.lines = self.content.splitlines()
        except Exception as e:
            return self._error_result(f"Error reading file: {e}")

        clean_code = self._strip_comments(self.content)

        libraries = self._extract_libraries(clean_code)
        entities = self._extract_entities(clean_code)
        architectures = self._extract_architectures(clean_code)
        instances = self._extract_instances(clean_code)
        processes = self._extract_processes(clean_code)

        # Map entities to "classes" for graph interoperability
        graph_classes = []
        for ent in entities:
            graph_classes.append({
                "name": ent["name"],
                "kind": "entity",
                "qualified_name": ent["name"],
                "line_start": ent["line_start"],
                "line_end": ent["line_end"],
                "bases": [],
                "methods": [],
                "class_variables": [f"{p['name']} ({p['direction']} {p['type']})" for p in ent.get("ports", [])],
                "decorators": ["vhdl_entity"],
                "docstring": ent.get("docstring"),
                "is_abstract": False,
                "ports": ent.get("ports", []),
                "generics": ent.get("generics", []),
            })

        for arch in architectures:
            graph_classes.append({
                "name": f"{arch['name']}_of_{arch['entity']}",
                "kind": "architecture",
                "qualified_name": f"{arch['entity']}::{arch['name']}",
                "line_start": arch["line_start"],
                "line_end": arch["line_end"],
                "bases": [arch["entity"]],
                "methods": [],
                "class_variables": [f"signal {s['name']}: {s['type']}" for s in arch.get("signals", [])],
                "decorators": ["vhdl_architecture"],
                "docstring": None,
                "is_abstract": False,
                "components": arch.get("components", []),
            })

        # Map processes to "functions"
        graph_functions = []
        for pr in processes:
            graph_functions.append({
                "name": pr["label"],
                "class_name": pr.get("architecture"),
                "qualified_name": f"{pr.get('architecture', 'top')}::{pr['label']}",
                "line_start": pr["line_start"],
                "line_end": pr["line_end"],
                "parameters": [{"name": s, "type": "sensitivity_signal"} for s in pr.get("sensitivity_list", [])],
                "return_type": None,
                "decorators": ["vhdl_process"],
                "docstring": None,
                "is_async": True,
                "is_property": False,
                "is_static": False,
                "is_classmethod": False,
                "local_calls": [],
                "complexity_indicator": "MEDIUM",
            })

        # Map component instantiations to calls
        graph_calls = []
        for inst in instances:
            graph_calls.append({
                "name": inst["component"],
                "instance": inst["label"],
                "line": inst["line"],
            })

        return {
            "file": self.relative_path,
            "language": "VHDL",
            "classes": graph_classes,
            "functions": graph_functions,
            "imports": libraries,
            "calls": graph_calls,
            "vhdl_metadata": {
                "entities": entities,
                "architectures": architectures,
                "instances": instances,
                "processes": processes,
            },
            "success": True,
            "errors": [],
        }

    def _strip_comments(self, code: str) -> str:
        """Strip VHDL comments (-- ...)."""
        return re.sub(r'--.*?$', '', code, flags=re.MULTILINE)

    def _extract_libraries(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract library and use statements."""
        imports = []
        for idx, line in enumerate(clean_code.splitlines(), start=1):
            line_str = line.strip()
            # library IEEE;
            lib_m = re.match(r'^\s*library\s+([A-Za-z0-9_]+)\s*;', line_str, re.IGNORECASE)
            if lib_m:
                lib_name = lib_m.group(1)
                imports.append({
                    "module": lib_name,
                    "name": lib_name,
                    "alias": None,
                    "line": idx,
                    "is_relative": False,
                    "level": 0,
                    "is_stdlib": lib_name.upper() in {"IEEE", "STD", "WORK"},
                    "type": "library",
                })
            # use IEEE.STD_LOGIC_1164.ALL;
            use_m = re.match(r'^\s*use\s+([A-Za-z0-9_\.]+)\s*;', line_str, re.IGNORECASE)
            if use_m:
                use_path = use_m.group(1)
                imports.append({
                    "module": use_path,
                    "name": use_path.split(".")[-1],
                    "alias": None,
                    "line": idx,
                    "is_relative": False,
                    "level": 0,
                    "is_stdlib": use_path.upper().startswith(("IEEE.", "STD.")),
                    "type": "use",
                })
        return imports

    def _extract_entities(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract VHDL entity declarations and port specifications."""
        entities = []
        # entity Name is [generic (...);] [port (...);] end [entity] [Name];
        pattern = r'\bentity\s+([A-Za-z0-9_]+)\s+is\b([\s\S]*?)\bend(?:\s+entity)?(?:\s+[A-Za-z0-9_]+)?\s*;'
        for m in re.finditer(pattern, clean_code, re.IGNORECASE):
            name = m.group(1)
            body = m.group(2)
            start_pos = m.start()
            line_start = clean_code[:start_pos].count("\n") + 1
            line_end = clean_code[:m.end()].count("\n") + 1

            ports = self._extract_ports(body)
            generics = self._extract_generics(body)

            entities.append({
                "name": name,
                "line_start": line_start,
                "line_end": line_end,
                "ports": ports,
                "generics": generics,
                "docstring": self._find_leading_docstring(line_start),
            })
        return entities

    def _extract_ports(self, body: str) -> List[Dict[str, Any]]:
        """Extract ports from an entity or component port block with nested parenthesis support."""
        ports = []
        m = re.search(r'\bport\s*\(', body, re.IGNORECASE)
        if not m:
            return ports
        start = m.end() - 1
        depth = 0
        end = -1
        for i in range(start, len(body)):
            if body[i] == '(':
                depth += 1
            elif body[i] == ')':
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            return ports
        raw_ports = body[start + 1:end]
        for item in raw_ports.split(";"):
            item = item.strip()
            if ":" in item:
                names_part, rest = item.split(":", 1)
                rest = rest.strip()
                # rest format: [in|out|inout|buffer] type [:= default]
                m_dir = re.match(r'^(inout|in|out|buffer)\s+(.*)', rest, re.IGNORECASE)
                direction = m_dir.group(1).lower() if m_dir else "in"
                ptype = m_dir.group(2).split(":=")[0].strip() if m_dir else rest.split(":=")[0].strip()

                for n in names_part.split(","):
                    ports.append({
                        "name": n.strip(),
                        "direction": direction,
                        "type": ptype,
                    })
        return ports

    def _extract_generics(self, body: str) -> List[Dict[str, Any]]:
        """Extract generic parameters with nested parenthesis support."""
        generics = []
        m = re.search(r'\bgeneric\s*\(', body, re.IGNORECASE)
        if not m:
            return generics
        start = m.end() - 1
        depth = 0
        end = -1
        for i in range(start, len(body)):
            if body[i] == '(':
                depth += 1
            elif body[i] == ')':
                depth -= 1
                if depth == 0:
                    end = i
                    break
        if end == -1:
            return generics
        raw_gen = body[start + 1:end]
        for item in raw_gen.split(";"):
            if ":" in item:
                name, ptype = item.split(":", 1)
                generics.append({"name": name.strip(), "type": ptype.strip()})
        return generics

    def _extract_architectures(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract VHDL architecture definitions."""
        archs = []
        pattern = r'\barchitecture\s+([A-Za-z0-9_]+)\s+of\s+([A-Za-z0-9_]+)\s+is\b([\s\S]*?)\bbegin\b([\s\S]*?)\bend(?:\s+architecture)?(?:\s+[A-Za-z0-9_]+)?\s*;'
        for m in re.finditer(pattern, clean_code, re.IGNORECASE):
            arch_name = m.group(1)
            entity_name = m.group(2)
            declarations = m.group(3)
            behavior = m.group(4)

            line_start = clean_code[:m.start()].count("\n") + 1
            line_end = clean_code[:m.end()].count("\n") + 1

            signals = self._extract_signals(declarations)
            components = self._extract_components(declarations)

            archs.append({
                "name": arch_name,
                "entity": entity_name,
                "line_start": line_start,
                "line_end": line_end,
                "signals": signals,
                "components": components,
            })
        return archs

    def _extract_signals(self, decl_block: str) -> List[Dict[str, Any]]:
        """Extract internal signals declared in an architecture."""
        signals = []
        pattern = r'\bsignal\s+([A-Za-z0-9_,\s]+):\s*([^;]+);'
        for m in re.finditer(pattern, decl_block, re.IGNORECASE):
            names_raw = m.group(1)
            stype = m.group(2).split(":=")[0].strip()
            for n in names_raw.split(","):
                signals.append({"name": n.strip(), "type": stype})
        return signals

    def _extract_components(self, decl_block: str) -> List[Dict[str, Any]]:
        """Extract component declarations inside an architecture."""
        components = []
        pattern = r'\bcomponent\s+([A-Za-z0-9_]+)\s*(?:is)?\b([\s\S]*?)\bend\s+component(?:\s+[A-Za-z0-9_]+)?\s*;'
        for m in re.finditer(pattern, decl_block, re.IGNORECASE):
            components.append({
                "name": m.group(1),
                "ports": self._extract_ports(m.group(2)),
            })
        return components

    def _extract_instances(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract component instantiations (label: component port map (...);)."""
        instances = []
        pattern = r'([A-Za-z0-9_]+)\s*:\s*(?:component\s+)?([A-Za-z0-9_]+)\s*(?:generic\s+map\s*\([^)]*\)\s*)?port\s+map\s*\(([\s\S]*?)\)\s*;'
        for m in re.finditer(pattern, clean_code, re.IGNORECASE):
            label = m.group(1)
            comp_name = m.group(2)
            port_map_raw = m.group(3)
            line = clean_code[:m.start()].count("\n") + 1

            # Parse port mappings
            port_connections = []
            for mapping in port_map_raw.split(","):
                if "=>" in mapping:
                    formal, actual = mapping.split("=>", 1)
                    port_connections.append({"formal": formal.strip(), "actual": actual.strip()})
                elif mapping.strip():
                    port_connections.append({"actual": mapping.strip()})

            instances.append({
                "label": label,
                "component": comp_name,
                "line": line,
                "connections": port_connections,
            })
        return instances

    def _extract_processes(self, clean_code: str) -> List[Dict[str, Any]]:
        """Extract processes with sensitivity lists."""
        processes = []
        pattern = r'(?:([A-Za-z0-9_]+)\s*:\s*)?\bprocess\s*(?:\(([^)]*)\))?\s*(?:is)?\b([\s\S]*?)\bend\s+process(?:\s+[A-Za-z0-9_]+)?\s*;'
        idx = 1
        for m in re.finditer(pattern, clean_code, re.IGNORECASE):
            label = m.group(1) or f"process_{idx}"
            sens_list_raw = m.group(2)
            sens_list = [s.strip() for s in sens_list_raw.split(",") if s.strip()] if sens_list_raw else []
            line_start = clean_code[:m.start()].count("\n") + 1
            line_end = clean_code[:m.end()].count("\n") + 1

            processes.append({
                "label": label,
                "sensitivity_list": sens_list,
                "line_start": line_start,
                "line_end": line_end,
            })
            idx += 1
        return processes

    def _find_leading_docstring(self, line_num: int) -> Optional[str]:
        if line_num <= 1:
            return None
        comments = []
        idx = line_num - 2
        while idx >= 0:
            line = self.lines[idx].strip()
            if line.startswith("--"):
                comments.insert(0, line.lstrip("-").strip())
                idx -= 1
            else:
                break
        return "\n".join(comments) if comments else None

    def _error_result(self, message: str) -> Dict[str, Any]:
        return {
            "file": self.relative_path,
            "language": "VHDL",
            "classes": [],
            "functions": [],
            "imports": [],
            "calls": [],
            "success": False,
            "errors": [{"message": message}],
        }
