"""
Central SDLC Mode Registry for Reverse Engineering Platform.
Defines supported modes, configurations, finding priority weights, and workflow mappings.
"""
from typing import Dict, Any, List, Optional
from backend.sdlc.models import SDLCModeId, SDLCModeInfo

# All 14 existing pages in the platform
ALL_PAGES = [
    "dashboard",
    "architecture",
    "call-graph",
    "uml",
    "slicing",
    "imports",
    "code",
    "tracing",
    "verification",
    "security",
    "standards",
    "impact",
    "ask",
    "report",
]

# Mode configurations
SDLC_MODES: Dict[str, SDLCModeInfo] = {
    SDLCModeId.REVERSE_ENGINEERING.value: SDLCModeInfo(
        id=SDLCModeId.REVERSE_ENGINEERING.value,
        label="Reverse Engineering",
        short_desc="Comprehensive system comprehension, PKG exploration, and architectural recovery.",
        description=(
            "Designed for onboarding, exploring legacy systems, and discovering undocumented software architectures. "
            "Prioritizes full Program Knowledge Graph connectivity, inter-module call hierarchies, SysML block modeling, "
            "program slicing, and evidence-grounded dependency recovery."
        ),
        icon="Network",
        primary_focus=[
            "Architecture Reconstruction",
            "Knowledge Graph Traversal",
            "Call Hierarchy Tracing",
            "SysML Block Modeling",
            "Hierarchical Program Slicing",
        ],
        primary_pages=[
            "architecture",
            "call-graph",
            "uml",
            "slicing",
            "imports",
            # Remaining comprehensive pages
            "dashboard",
            "code",
            "tracing",
            "verification",
            "security",
            "standards",
            "impact",
            "ask",
            "report",
        ],
        category_weights={
            "Security & Vulnerabilities": 1.0,
            "Memory & Safety": 1.0,
            "Coding Standards & Style": 1.0,
            "Maintainability & Clean Code": 1.0,
            "Resource Management": 1.0,
            "Error & Exception Handling": 1.0,
            "Security": 1.0,
            "Memory": 1.0,
            "Coding Standards": 1.0,
            "Maintainability": 1.0,
            "Resources": 1.0,
            "Error Handling": 1.0,
        },
    ),
    SDLCModeId.DEVELOPMENT.value: SDLCModeInfo(
        id=SDLCModeId.DEVELOPMENT.value,
        label="Active Development",
        short_desc="Sprint code quality, coding standards compliance, API health, and change risk.",
        description=(
            "Aimed at teams actively building and modifying software. Focuses on code quality gates, "
            "clean code standards, safe API contracts, import cleanliness, and newly modified code paths."
        ),
        icon="Code2",
        primary_focus=[
            "Coding Standards & Clean Code",
            "API Contract Integrity",
            "Import Boundary Health",
            "Active Development Quality Gates",
            "New & Modified Code Review",
        ],
        primary_pages=[
            "code",
            "standards",
            "architecture",
            "imports",
            "ask",
            # Remaining pages
            "dashboard",
            "call-graph",
            "verification",
            "security",
            "uml",
            "slicing",
            "tracing",
            "impact",
            "report",
        ],
        category_weights={
            "Coding Standards & Style": 2.2,
            "Coding Standards": 2.2,
            "Error & Exception Handling": 1.8,
            "Error Handling": 1.8,
            "Maintainability & Clean Code": 1.8,
            "Maintainability": 1.8,
            "Security & Vulnerabilities": 1.2,
            "Security": 1.2,
            "Memory & Safety": 1.2,
            "Memory": 1.2,
            "Resource Management": 1.0,
            "Resources": 1.0,
        },
    ),
    SDLCModeId.MAINTENANCE.value: SDLCModeInfo(
        id=SDLCModeId.MAINTENANCE.value,
        label="Maintenance & Refactoring",
        short_desc="Technical debt detection, architectural hotspots, fragile coupling, and change impact.",
        description=(
            "Aimed at sustaining engineering and bug fixing. Identifies structural bottlenecks, high fan-in/fan-out "
            "hotspots, fragile dependency coupling, orphan nodes, and predicts the blast radius of code changes."
        ),
        icon="Zap",
        primary_focus=[
            "Technical Debt Identification",
            "Structural Fragility & Hotspots",
            "Change Impact Radius",
            "Call Hierarchy Coupling",
            "Orphan & Unresolved Graph Elements",
        ],
        primary_pages=[
            "impact",
            "call-graph",
            "slicing",
            "verification",
            "architecture",
            # Remaining pages
            "dashboard",
            "code",
            "imports",
            "standards",
            "security",
            "uml",
            "tracing",
            "ask",
            "report",
        ],
        category_weights={
            "Maintainability & Clean Code": 2.2,
            "Maintainability": 2.2,
            "Error & Exception Handling": 2.0,
            "Error Handling": 2.0,
            "Resource Management": 1.8,
            "Resources": 1.8,
            "Memory & Safety": 1.4,
            "Memory": 1.4,
            "Security & Vulnerabilities": 1.2,
            "Security": 1.2,
            "Coding Standards & Style": 0.8,
            "Coding Standards": 0.8,
        },
    ),
    SDLCModeId.MODERNIZATION.value: SDLCModeInfo(
        id=SDLCModeId.MODERNIZATION.value,
        label="Modernization & Migration",
        short_desc="Monolithic decomposition candidates, legacy pattern discovery, and package audit.",
        description=(
            "Designed for cloud-native migration, legacy modernization, and monolithic decomposition. "
            "Surfaces large monolithic files (>400 LOC), highly coupled modules, legacy third-party dependencies, "
            "and architectural slicing boundaries."
        ),
        icon="Layers",
        primary_focus=[
            "Monolithic Decomposition Targets",
            "Inter-Module Coupling Auditing",
            "Legacy Dependency Retirement",
            "Architectural Slicing Boundaries",
            "SysML Component Partitioning",
        ],
        primary_pages=[
            "uml",
            "slicing",
            "imports",
            "architecture",
            "impact",
            # Remaining pages
            "dashboard",
            "call-graph",
            "code",
            "verification",
            "standards",
            "security",
            "tracing",
            "ask",
            "report",
        ],
        category_weights={
            "Maintainability & Clean Code": 2.0,
            "Maintainability": 2.0,
            "Resource Management": 1.8,
            "Resources": 1.8,
            "Coding Standards & Style": 1.5,
            "Coding Standards": 1.5,
            "Error & Exception Handling": 1.4,
            "Error Handling": 1.4,
            "Security & Vulnerabilities": 1.1,
            "Security": 1.1,
            "Memory & Safety": 1.0,
            "Memory": 1.0,
        },
    ),
    SDLCModeId.SECURITY_RELIABILITY.value: SDLCModeInfo(
        id=SDLCModeId.SECURITY_RELIABILITY.value,
        label="Security & Reliability",
        short_desc="Static vulnerability triage, memory safety enforcement, and crash resilience.",
        description=(
            "Designed for security audits, compliance scanning, and mission-critical reliability verification. "
            "Elevates high-severity static security vulnerabilities, memory bounds hazards, and unhandled exception paths."
        ),
        icon="ShieldCheck",
        primary_focus=[
            "Critical Static Vulnerability Triage",
            "Memory & Pointer Safety Audits",
            "Crash & Exception Barrier Verification",
            "Resource Leak Detection",
            "Traceability Matrix to Compliance Rules",
        ],
        primary_pages=[
            "security",
            "verification",
            "tracing",
            "standards",
            "impact",
            # Remaining pages
            "dashboard",
            "architecture",
            "call-graph",
            "code",
            "imports",
            "slicing",
            "uml",
            "ask",
            "report",
        ],
        category_weights={
            "Security & Vulnerabilities": 2.5,
            "Security": 2.5,
            "Memory & Safety": 2.0,
            "Memory": 2.0,
            "Error & Exception Handling": 1.8,
            "Error Handling": 1.8,
            "Resource Management": 1.5,
            "Resources": 1.5,
            "Maintainability & Clean Code": 0.7,
            "Maintainability": 0.7,
            "Coding Standards & Style": 0.5,
            "Coding Standards": 0.5,
        },
    ),
}

DEFAULT_SDLC_MODE = SDLCModeId.REVERSE_ENGINEERING.value


def get_sdlc_mode_config(mode_id: Optional[str]) -> SDLCModeInfo:
    """
    Retrieve mode configuration.
    If mode_id is None, returns the default Reverse Engineering mode config.
    If mode_id is provided and unknown, raises ValueError.
    """
    if mode_id is None:
        return SDLC_MODES[DEFAULT_SDLC_MODE]
    clean_id = mode_id.strip().lower()
    if clean_id not in SDLC_MODES:
        raise ValueError(f"Invalid SDLC mode '{mode_id}'. Supported modes: {list(SDLC_MODES.keys())}")
    return SDLC_MODES[clean_id]


def list_all_sdlc_modes() -> List[SDLCModeInfo]:
    """Return all registered SDLC mode definitions in standard display order."""
    return [
        SDLC_MODES[SDLCModeId.REVERSE_ENGINEERING.value],
        SDLC_MODES[SDLCModeId.DEVELOPMENT.value],
        SDLC_MODES[SDLCModeId.MAINTENANCE.value],
        SDLC_MODES[SDLCModeId.MODERNIZATION.value],
        SDLC_MODES[SDLCModeId.SECURITY_RELIABILITY.value],
    ]


def is_valid_sdlc_mode(mode_id: Optional[str]) -> bool:
    """Check if a mode ID is registered in the SDLC catalog."""
    if not mode_id:
        return False
    return mode_id.strip().lower() in SDLC_MODES
