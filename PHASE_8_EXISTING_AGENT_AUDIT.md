# PHASE 8 – EXISTING AGENT ARCHITECTURE & SUBSYSTEM AUDIT

**Project:** Agentic AI-Based Automated Software Reverse Engineering Platform  
**Phase:** Phase 8 – Specialized LangGraph Agents  
**Audit Date:** November 26, 2026  
**Status:** COMPLETE – Pre-Implementation Audit & Gap Analysis

---

## 1. Executive Summary

A comprehensive audit of the backend repository was performed to evaluate the existing agent modules, LangGraph state abstractions, static analysis engines, knowledge graphs, parsers, retrieval services, SysML generators, requirements extractors, verification scanners, and document generators across Phases 1 through 7.

### Primary Findings:
1. **Existing LangGraph Implementation:** `backend/agents/orchestrator.py` contains an 8-node LangGraph pipeline (`planner`, `retrieval`, `code_analysis`, `graph_analysis`, `reasoning`, `verification`, `confidence`, `report`) built specifically for single-turn interactive Q&A.
2. **Phase 1–7 Subsystem Richness:** High-quality deterministic underlying services exist across the platform:
   - Language parsing across 8 languages (`backend/parsers/`)
   - Repository manifest and structure reconnaissance (`backend/analysis/discovery.py`)
   - AST entity and dependency extraction (`backend/analysis/extractor.py`, `dependency_extractor.py`, `import_analyzer.py`)
   - Program Knowledge Graph construction and persistence (`backend/graphs/knowledge_graph.py`)
   - Hierarchical Program Slicing (`backend/slicing/slicer.py`)
   - Hybrid RAG retrieval combining BM25, vector search, and graph expansion (`backend/retrieval/`)
   - SysML IR and 6-diagram generator (`backend/sysml/`)
   - Requirements extraction, IEEE-830 SRS, FRD, SRD, ADD, V-Model generators, and multi-format exporters (`backend/reqeng/`)
   - Traceability matrices and change impact analysis (`backend/tracing/`)
   - Multi-language coding standards and MISRA heuristic engine (`backend/verification/coding_standards.py`)
   - Static security scanner with pattern-based CWE rules (`backend/verification/security_scanner.py`)
   - Evidence-based claim verifier (`backend/verification/verifier.py`)
   - System Reconstruction Report generator (`backend/documentation/generator.py`)
3. **Current Agent Gap:** None of the 17 specialized agents required by Phase 8 currently exist as independent, typed, LangGraph-compatible agents with structured inputs, structured outputs, evidence provenance tracking, and individual execution APIs.
4. **Preservation Commitment:** Phases 1–7 services are verified, robust, and must be preserved without rewrites. The 17 agents will wrap, coordinate, and expose these existing services through a unified, typed agent architecture.

---

## 2. Audit of the 17 Specialized Agents

Below is the detailed status evaluation for each of the 17 specialized agents:

| Agent # | Agent Name | Current Status | Existing Reusable Module(s) | Missing Capabilities to Implement |
| :---: | :--- | :---: | :--- | :--- |
| **1** | **Repository Reconnaissance Agent** | Partial | `backend/analysis/discovery.py` (`scan_repository`), `backend/analysis/extractor.py` | Typed agent interface, framework detection synthesis, entry-point classification, complexity estimation, exclusion auditing. |
| **2** | **Source-Code Parsing Agent** | Partial | `backend/parsers/dispatcher.py`, `python_parser.py`, `javascript_parser.py`, `c_cpp_parser.py`, `java_parser.py`, `ada_parser.py`, `vhdl_parser.py` | Multi-language coordinator agent, parser syntax error auditing, construct coverage reporting, typed entity summary schema. |
| **3** | **Dependency & Call Graph Agent** | Partial | `backend/analysis/dependency_extractor.py`, `import_analyzer.py`, `backend/graphs/knowledge_graph.py` | Typed graph validation agent, circular dependency detection, inheritance path tracing, unresolved relationship cataloging. |
| **4** | **Data-Flow & Control-Flow Agent** | Partial | `backend/slicing/slicer.py` (def-use, control dependencies), `backend/analysis/impact.py` | Explicit data-flow path extractor agent, variable lifecycle analysis, control-flow branch auditing, non-fabrication boundary reporting. |
| **5** | **Program Slicing Agent** | Partial | `backend/slicing/slicer.py` (`compute_slice` forward/backward/feature) | Typed slicing agent wrapper, explanation generation for entity inclusion in slice, hierarchical level selection (function, class, module). |
| **6** | **Program Knowledge Graph Agent** | Partial | `backend/graphs/knowledge_graph.py` (`KnowledgeGraphBuilder`, `GraphNode`, `GraphEdge`) | Graph consistency validator agent, entity resolution reconciliation, node/edge provenance auditor, graph traversal query interface. |
| **7** | **RAG & Context Retrieval Agent** | Partial | `backend/retrieval/service.py` (`RetrievalService`), `lexical.py`, `vector_store.py`, `graph_retriever.py` | Multi-modal retrieval agent, intent-driven candidate ranker, duplicate chunk filter, evidence linkage validation. |
| **8** | **Architecture & SysML Agent** | Partial | `backend/sysml/` (`extractor.py`, `generator.py`, `ir.py`, `validator.py`), `backend/uml/generator.py` | Component-interface reconciliation agent, diagram semantic validator, inferred vs. verified element separation. |
| **9** | **Requirements Engineering Agent** | Partial | `backend/reqeng/extractor.py` (`RequirementExtractor`), `backend/reqeng/service.py` | Typed requirements agent, functional/non-functional categorization, stakeholder confirmation flagging, requirement provenance verification. |
| **10** | **Algorithm Design Agent** | Partial | `backend/reqeng/add.py` (`generate_add`), `backend/analysis/extractor.py` | Algorithm identification agent, precondition/postcondition extraction, pseudocode synthesis, justified complexity derivation. |
| **11** | **Traceability Agent** | Partial | `backend/tracing/tracer.py` (`compute_trace`), `backend/tracing/requirements.py`, `backend/analysis/impact.py` | Bidirectional traceability agent, matrix generation, orphaned requirement / code detection, change impact blast-radius computation. |
| **12** | **Coding Standard & MISRA Agent** | Partial | `backend/verification/coding_standards.py` (`CodingStandardsChecker`) | Language-adaptive rule dispatcher agent, violation explanation & remediation generator, license/certification disclaimer enforcement. |
| **13** | **Security & Safety Agent** | Partial | `backend/verification/security_scanner.py` (`SECURITY_RULES`, pattern scanner) | Evidence-linked vulnerability agent, CWE mapping, risk scoring, unsafe memory & injection analysis, host execution ban enforcement. |
| **14** | **Document Generation Agent** | Partial | `backend/reqeng/` (`srs.py`, `frd.py`, `srd.py`, `add.py`, `vmodel.py`, `export.py`, `service.py`) | Multi-document generation agent coordinator, template configuration validator, multi-format export manager (MD, JSON, DOCX, PDF). |
| **15** | **Verification & Validation Agent** | Partial | `backend/verification/verifier.py` (`verify_claim`, `verify_project_claims`), `engine.py` | Independent claim validation agent, contradiction detector, evidence insufficiency marker, AST/graph cross-examiner. |
| **16** | **Counterfactual & Relationship Validation Agent** | Placeholder | `backend/verification/verifier.py` (basic heuristic) | RECoRD-inspired counterfactual reasoning agent, spurious dependency detection, static verification vs dynamic observation separation. |
| **17** | **Reporting & Confidence Agent** | Partial | `backend/documentation/generator.py` (`generate_report`), `backend/documentation/report.py` | Multi-agent output consolidator agent, non-hallucinated confidence derivation, evidence coverage score, comprehensive report export. |

---

## 3. Existing Subsystems & Reusable File Paths

### 3.1 Core Architecture & Database
- `backend/models/database.py`: Core SQLAlchemy models (`Project`, `RepositoryFile`, `Symbol`, `GraphNode`, `GraphEdge`, `Claim`, `Evidence`, `VerificationResult`, `ProgramSlice`, `TraceLink`).
- `backend/core/database.py`: Async engine, session management, schema migration routines.
- `backend/core/config.py`: Environment configurations, model keys, analysis limits.

### 3.2 Discovery & Parsers (Phases 2 & 3)
- `backend/analysis/discovery.py`: Repository scanner, language detection, framework detection, config parsing.
- `backend/parsers/dispatcher.py`: Language parser dispatcher.
- `backend/parsers/python_parser.py`: Python AST parser.
- `backend/parsers/javascript_parser.py`: JavaScript/TypeScript parser.
- `backend/parsers/c_cpp_parser.py`: C/C++ regex & structural parser.
- `backend/parsers/java_parser.py`: Java class & method parser.
- `backend/parsers/ada_parser.py`: Ada package & subprogram parser.
- `backend/parsers/vhdl_parser.py`: VHDL entity & architecture parser.

### 3.3 Program Knowledge Graph & Slicing (Phases 4 & 5)
- `backend/graphs/knowledge_graph.py`: PKG node/edge creator, call graph extractor, graph query helpers.
- `backend/analysis/dependency_extractor.py`: Import and dependency extractor.
- `backend/analysis/import_analyzer.py`: Multi-language import resolver.
- `backend/slicing/slicer.py`: Forward, backward, and feature slicing based on PKG traversal.
- `backend/sysml/`: SysML internal representation, 6 diagram generators (BDD, IBD, Req, Act, Seq, State).
- `backend/uml/generator.py`: Class & component UML diagram generation.

### 3.4 Requirements & Documents (Phase 7)
- `backend/reqeng/extractor.py`: Requirement extraction from AST & PKG.
- `backend/reqeng/srs.py`: IEEE-830 Software Requirements Specification generator.
- `backend/reqeng/frd.py`: Functional Requirements Document generator.
- `backend/reqeng/srd.py`: Software Requirements Document generator.
- `backend/reqeng/add.py`: Algorithm Design Document generator with pseudocode and flowcharts.
- `backend/reqeng/vmodel.py`: V-Model Verification & Validation mapping document generator.
- `backend/reqeng/export.py`: Publication-grade Word (DOCX with native tables) and PDF (ReportLab with auto-wrapping) exporter.
- `backend/reqeng/service.py`: Document lifecycle management, versioning, safe deletion.

### 3.5 Verification & Security (Phases 3 & 4)
- `backend/verification/coding_standards.py`: Multi-language rule checker (PEP 8, MISRA heuristics, Java conventions).
- `backend/verification/security_scanner.py`: CWE pattern scanner for hardcoded credentials, eval/exec, SQL injection, buffer overflows.
- `backend/verification/verifier.py`: Evidence verifier checking claims against AST/graph nodes.
- `backend/tracing/tracer.py`: Bidirectional requirement-to-code traceability.

---

## 4. Missing Functionality to Implement in Phase 8

1. **Common Agent Architecture (`backend/agents/base.py`):**
   - Base `Agent` class defining standard execution flow: `validate_input -> execute -> extract_evidence -> validate_output -> return_state`.
   - Typed Pydantic schemas for `AgentInput`, `AgentOutput`, `EvidenceProvenance`, and `ExecutionMetadata`.
   - Common execution statuses: `PENDING`, `RUNNING`, `COMPLETED`, `PARTIALLY_COMPLETED`, `FAILED`, `BLOCKED`.
   - Grounding categories: Extracted facts, Statically inferred relationships, Dynamically observed results, LLM interpretations, Unverified assumptions.
2. **Unified Agent State Interface (`backend/agents/state.py`):**
   - Extension of `ReverseEngineeringState` into a modular, typed state interface supporting all 17 agent outputs while maintaining complete backward compatibility with existing Q&A workflows.
3. **17 Modular Agent Implementations (`backend/agents/specialized/`):**
   - Individual modules for Agents 1 through 17 wrapping deterministic engines and LLM interpretation where appropriate.
   - Independent execution capabilities with fallback to deterministic algorithms when LLMs are unconfigured.
4. **Agent Registry & Discovery (`backend/agents/registry.py`):**
   - Central registry for metadata, capabilities, descriptions, tool requirements, and schema introspection for all 17 agents.
5. **REST API Routes (`backend/agents/router.py`):**
   - `GET /api/v1/projects/{project_id}/agents`: List all 17 agents with capabilities, descriptions, and statuses.
   - `GET /api/v1/projects/{project_id}/agents/{agent_id}`: Get agent metadata, schemas, and recent results.
   - `POST /api/v1/projects/{project_id}/agents/{agent_id}/execute`: Execute an individual agent with structured input and receive structured output.
6. **Dedicated Test Suite:**
   - `tests/backend/test_phase8_agents.py` testing each agent independently, schemas, error recovery, and evidence preservation.

---

## 5. Dependencies and Integration Requirements

- **LangGraph & LangChain:** Reuses existing installed packages (`langgraph`, `langchain-core`, `langchain-openai`, `langchain-google-genai`, `langchain-anthropic`).
- **Pydantic v2:** Typed input/output validation.
- **SQLAlchemy Async:** Seamless session sharing with existing project and graph models.
- **Deterministic-First Policy:** If an LLM is not configured, agents must execute their deterministic analysis modules and return verified facts without halting.

---

## 6. Proposed Implementation Sequence

1. **Step 1:** Establish Common Agent Architecture (`backend/agents/base.py`) & Typed State (`backend/agents/state.py`).
2. **Step 2:** Implement Core Discovery & Analysis Agents (Agents 1, 2, 3, 4, 5, 6).
3. **Step 3:** Implement Retrieval, Architecture & Requirements Agents (Agents 7, 8, 9, 10, 11).
4. **Step 4:** Implement Verification, Security, Counterfactual & Document Agents (Agents 12, 13, 14, 15, 16, 17).
5. **Step 5:** Create Agent Registry (`backend/agents/registry.py`) and API Router (`backend/agents/router.py`).
6. **Step 6:** Mount API in `backend/main.py` and verify route registration.
7. **Step 7:** Develop dedicated comprehensive test suite (`tests/backend/test_phase8_agents.py`).
8. **Step 8:** Execute full regression testing (Phases 1–7 + Phase 8 + Frontend build).
9. **Step 9:** Produce Phase 8 deliverables (`PHASE_8_ARCHITECTURE_DESIGN.md`, `PHASE_8_AGENT_IMPLEMENTATION_REPORT.md`, `PHASE_8_TEST_REPORT.md`, `PHASE_8_AGENT_CAPABILITY_MATRIX.md`).

---

**Audit Conclusion:** The codebase provides mature underlying engines for all 17 capabilities. Phase 8 will systematically package, standardize, and expose these engines as 17 typed, independent, evidence-grounded LangGraph agents.
