from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import ClassVar

from vantex.repository.discovery import RepositorySnapshot


class LanguageCategory(str, Enum):
    """Top-level group used to split code from data and documentation."""

    CODE = "code"
    DATA = "data"
    DOCS = "docs"


@dataclass(frozen=True, slots=True)
class LanguageDefinition:
    """One curated entry in the language registry."""

    name: str
    category: LanguageCategory
    extensions: tuple[str, ...] = ()
    special_names: tuple[str, ...] = ()
    notes: str = ""


@dataclass(frozen=True, slots=True)
class LanguageDetection:
    language: str
    file_count: int
    percentage: float
    category: LanguageCategory


@dataclass(frozen=True, slots=True)
class LanguageReport:
    total_files: int
    detected_files: int
    languages: tuple[LanguageDetection, ...]
    data_and_docs: tuple[LanguageDetection, ...]

    @property
    def undetected_files(self) -> int:
        return self.total_files - self.detected_files


class LanguageDetector:
    """Detect languages from a curated, deterministic registry."""

    CODE = LanguageCategory.CODE
    DATA = LanguageCategory.DATA
    DOCS = LanguageCategory.DOCS

    LANGUAGE_REGISTRY: ClassVar[tuple[LanguageDefinition, ...]] = (
        # Systems and low-level languages.
        LanguageDefinition(
            "Assembly", CODE, (".asm", ".s", ".nasm"),
            notes="`.s` is shared with other assemblers.",
        ),
        LanguageDefinition("C", CODE, (".c", ".h"),
                           notes="`.h` is mapped to C by default."),
        LanguageDefinition(
            "C++", CODE,
            (".cpp", ".cc", ".cxx", ".hpp", ".hh", ".hxx"),
        ),
        LanguageDefinition("Objective-C", CODE, (".m",),
                           notes="`.m` is mapped to Objective-C."),
        LanguageDefinition("Objective-C++", CODE, (".mm",)),
        LanguageDefinition("Rust", CODE, (".rs",)),
        LanguageDefinition("Zig", CODE, (".zig",)),
        LanguageDefinition("Odin", CODE, (".odin",)),
        LanguageDefinition("Nim", CODE, (".nim",)),
        LanguageDefinition("V", CODE, (".v",),
                           notes="`.v` is mapped to V, not Verilog."),
        LanguageDefinition("D", CODE, (".d",)),
        LanguageDefinition("Carbon", CODE, (".carbon",)),
        LanguageDefinition("Mojo", CODE, (".mojo",)),
        LanguageDefinition("Go", CODE, (".go",), ("go.mod",)),
        LanguageDefinition("C#", CODE, (".cs",)),
        # JVM, web and mobile.
        LanguageDefinition("Java", CODE, (".java",)),
        LanguageDefinition("Kotlin", CODE, (".kt", ".kts")),
        LanguageDefinition("Scala", CODE, (".scala",)),
        LanguageDefinition(
            "Groovy", CODE, (".groovy", ".gradle"), ("Jenkinsfile",),
        ),
        LanguageDefinition(
            "Clojure", CODE, (".clj", ".cljs", ".cljc", ".edn"),
        ),
        LanguageDefinition(
            "JavaScript", CODE, (".js", ".jsx", ".mjs", ".cjs"),
        ),
        LanguageDefinition(
            "TypeScript", CODE,
            (".ts", ".tsx", ".cts", ".mts", ".d.ts"),
            notes="`.d.ts` is checked before `.ts`.",
        ),
        LanguageDefinition("Vue", CODE, (".vue",)),
        LanguageDefinition("Svelte", CODE, (".svelte",)),
        LanguageDefinition("Swift", CODE, (".swift",)),
        LanguageDefinition("Dart", CODE, (".dart",)),
        LanguageDefinition("PHP", CODE, (".php",)),
        LanguageDefinition(
            "Ruby", CODE, (".rb",),
            ("Gemfile", "Rakefile", "Vagrantfile"),
        ),
        # Scripting and functional languages.
        LanguageDefinition("Python", CODE, (".py",)),
        LanguageDefinition("Perl", CODE, (".pl",),
                           notes="`.pl` is mapped to Perl, not Prolog."),
        LanguageDefinition("Lua", CODE, (".lua",)),
        LanguageDefinition("R", CODE, (".r",)),
        LanguageDefinition("Julia", CODE, (".jl",)),
        LanguageDefinition("Elixir", CODE, (".ex", ".exs")),
        LanguageDefinition("Erlang", CODE, (".erl", ".hrl")),
        LanguageDefinition("Gleam", CODE, (".gleam",)),
        LanguageDefinition("Haskell", CODE, (".hs",)),
        LanguageDefinition("OCaml", CODE, (".ml", ".mli")),
        LanguageDefinition("F#", CODE, (".fs", ".fsx", ".fsi"),
                           notes="`.fs` is mapped to F#, not Forth."),
        LanguageDefinition("Scheme", CODE, (".scm", ".ss")),
        LanguageDefinition("Common Lisp", CODE, (".lisp", ".cl")),
        LanguageDefinition("Fortran", CODE, (".f", ".f90", ".f95")),
        LanguageDefinition("Ada", CODE, (".adb", ".ads")),
        LanguageDefinition("Pascal", CODE, (".pas",)),
        LanguageDefinition("COBOL", CODE, (".cob", ".cbl")),
        LanguageDefinition("Visual Basic", CODE, (".vb",)),
        # Shells, markup and configuration-as-code.
        LanguageDefinition("Shell", CODE, (".sh", ".bash", ".zsh", ".fish")),
        LanguageDefinition("PowerShell", CODE, (".ps1", ".psm1")),
        LanguageDefinition("Batch", CODE, (".bat", ".cmd")),
        LanguageDefinition("HTML", CODE, (".html", ".htm")),
        LanguageDefinition("CSS", CODE, (".css",)),
        LanguageDefinition("SCSS", CODE, (".scss",)),
        LanguageDefinition("Sass", CODE, (".sass",)),
        LanguageDefinition("Less", CODE, (".less",)),
        LanguageDefinition("GraphQL", CODE, (".graphql", ".gql")),
        LanguageDefinition("Protocol Buffers", CODE, (".proto",)),
        LanguageDefinition("Terraform", CODE, (".tf", ".tfvars")),
        LanguageDefinition("Nix", CODE, (".nix",)),
        LanguageDefinition("HCL", CODE, (".hcl",)),
        LanguageDefinition("Solidity", CODE, (".sol",)),
        LanguageDefinition(
            "Dockerfile", CODE,
            special_names=("Dockerfile", "Containerfile"),
        ),
        LanguageDefinition(
            "Makefile", CODE,
            special_names=("Makefile", "GNUmakefile"),
        ),
        LanguageDefinition(
            "CMake", CODE, special_names=("CMakeLists.txt",),
        ),
        LanguageDefinition("Procfile", CODE, special_names=("Procfile",)),
        # Data formats.
        LanguageDefinition("JSON", DATA, (".json",)),
        LanguageDefinition("YAML", DATA, (".yaml", ".yml")),
        LanguageDefinition("TOML", DATA, (".toml",)),
        LanguageDefinition("XML", DATA, (".xml",)),
        LanguageDefinition("INI", DATA, (".ini", ".cfg")),
        LanguageDefinition("CSV", DATA, (".csv",)),
        LanguageDefinition("SQL", DATA, (".sql",)),
        # Documentation formats.
        LanguageDefinition("Markdown", DOCS, (".md",)),
        LanguageDefinition("reStructuredText", DOCS, (".rst",)),
        LanguageDefinition("LaTeX", DOCS, (".tex",)),
        LanguageDefinition("AsciiDoc", DOCS, (".adoc", ".asciidoc")),
        LanguageDefinition("Org", DOCS, (".org",)),
    )

    DOT_SUFFIX_SPECIAL_NAMES: ClassVar[frozenset[str]] = frozenset({
        "dockerfile", "containerfile", "makefile", "gnustmakefile",
    })

    _SPECIAL_NAMES: ClassVar[dict[str, LanguageDefinition]] = {
        name.lower(): definition
        for definition in LANGUAGE_REGISTRY
        for name in definition.special_names
    }

    _EXTENSIONS: ClassVar[dict[str, LanguageDefinition]] = {
        extension.lower(): definition
        for definition in LANGUAGE_REGISTRY
        for extension in definition.extensions
    }

    _COMPOUND_EXTENSIONS: ClassVar[tuple[str, ...]] = tuple(
        sorted(
            (
                extension
                for extension in _EXTENSIONS
                if extension.count(".") > 1
            ),
            key=len,
            reverse=True,
        )
    )

    def detect(self, snapshot: RepositorySnapshot) -> LanguageReport:
        counts: Counter[LanguageDefinition] = Counter()
        detected_files = 0

        for file in snapshot.files:
            filename = file.path.rsplit("/", 1)[-1].lower()
            definition = self._match_special_name(filename)

            if definition is None:
                definition = self._match_compound_extension(filename)

            if definition is None:
                definition = self._EXTENSIONS.get(file.extension.lower())

            if definition is None:
                continue

            counts[definition] += 1
            detected_files += 1

        return LanguageReport(
            total_files=snapshot.file_count,
            detected_files=detected_files,
            languages=self._detections(counts, detected_files, self.CODE),
            data_and_docs=self._detections(
                counts,
                detected_files,
                (self.DATA, self.DOCS),
            ),
        )

    @classmethod
    def _match_special_name(
        cls,
        filename: str,
    ) -> LanguageDefinition | None:
        definition = cls._SPECIAL_NAMES.get(filename)
        if definition is not None:
            return definition

        for name in sorted(
            cls.DOT_SUFFIX_SPECIAL_NAMES,
            key=len,
            reverse=True,
        ):
            if (
                filename.startswith(name + ".")
                and name in cls._SPECIAL_NAMES
            ):
                return cls._SPECIAL_NAMES[name]

        return None

    @classmethod
    def _match_compound_extension(
        cls,
        filename: str,
    ) -> LanguageDefinition | None:
        for extension in cls._COMPOUND_EXTENSIONS:
            if filename.endswith(extension):
                return cls._EXTENSIONS[extension]

        return None

    @classmethod
    def _detections(
        cls,
        counts: Counter[LanguageDefinition],
        detected_files: int,
        categories: LanguageCategory | tuple[LanguageCategory, ...],
    ) -> tuple[LanguageDetection, ...]:
        wanted: tuple[LanguageCategory, ...]
        if isinstance(categories, LanguageCategory):
            wanted = (categories,)
        else:
            wanted = categories

        selected = [
            (definition, count)
            for definition, count in counts.items()
            if definition.category in wanted
        ]
        selected.sort(key=lambda item: (-item[1], item[0].name))

        return tuple(
            LanguageDetection(
                language=definition.name,
                file_count=count,
                percentage=round(count / detected_files * 100, 2),
                category=definition.category,
            )
            for definition, count in selected
        )
