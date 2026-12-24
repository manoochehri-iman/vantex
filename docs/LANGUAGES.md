# VANTEX language registry

All language detection comes from one curated registry in
`LanguageDetector.LANGUAGE_REGISTRY` in `src/vantex/languages/detector.py`.
Each entry has a category (`code`, `data` or `docs`), zero or more extensions,
zero or more special filenames, and a note when an extension is ambiguous.
Detection is a deterministic registry lookup, not content analysis.

Ambiguous extensions use a single fixed mapping recorded below (for example
`.h` to C, `.m` to Objective-C, `.d` to D, `.cl` to Common Lisp, `.fs` to F#,
`.v` to V, `.pl` to Perl and `.s` to Assembly). The notes document the choice
for readers; Markdown and JSON reports emit only the mapped language name and
no ambiguity marker, so the version 1 report contract stays stable. `.d.ts`
is checked before `.ts`.

To add a language, add one `LanguageDefinition` row in
`LanguageDetector.LANGUAGE_REGISTRY`, add a detection test, and update the
table below. A test keeps this table in sync with the registry.

| Language | Category | Extensions | Special names | Notes |
|---|---|---|---|---|
| `Assembly` | code | `.asm`, `.s`, `.nasm` |  | `.s` is shared with other assemblers. |
| `C` | code | `.c`, `.h` |  | `.h` is mapped to C by default. |
| `C++` | code | `.cpp`, `.cc`, `.cxx`, `.hpp`, `.hh`, `.hxx` |  |  |
| `Objective-C` | code | `.m` |  | `.m` is mapped to Objective-C. |
| `Objective-C++` | code | `.mm` |  |  |
| `Rust` | code | `.rs` |  |  |
| `Zig` | code | `.zig` |  |  |
| `Odin` | code | `.odin` |  |  |
| `Nim` | code | `.nim` |  |  |
| `V` | code | `.v` |  | `.v` is mapped to V, not Verilog. |
| `D` | code | `.d` |  |  |
| `Carbon` | code | `.carbon` |  |  |
| `Mojo` | code | `.mojo` |  |  |
| `Go` | code | `.go` | `go.mod` |  |
| `C#` | code | `.cs` |  |  |
| `Java` | code | `.java` |  |  |
| `Kotlin` | code | `.kt`, `.kts` |  |  |
| `Scala` | code | `.scala` |  |  |
| `Groovy` | code | `.groovy`, `.gradle` | `Jenkinsfile` |  |
| `Clojure` | code | `.clj`, `.cljs`, `.cljc`, `.edn` |  |  |
| `JavaScript` | code | `.js`, `.jsx`, `.mjs`, `.cjs` |  |  |
| `TypeScript` | code | `.ts`, `.tsx`, `.cts`, `.mts`, `.d.ts` |  | `.d.ts` is checked before `.ts`. |
| `Vue` | code | `.vue` |  |  |
| `Svelte` | code | `.svelte` |  |  |
| `Swift` | code | `.swift` |  |  |
| `Dart` | code | `.dart` |  |  |
| `PHP` | code | `.php` |  |  |
| `Ruby` | code | `.rb` | `Gemfile`, `Rakefile`, `Vagrantfile` |  |
| `Python` | code | `.py` |  |  |
| `Perl` | code | `.pl` |  | `.pl` is mapped to Perl, not Prolog. |
| `Lua` | code | `.lua` |  |  |
| `R` | code | `.r` |  |  |
| `Julia` | code | `.jl` |  |  |
| `Elixir` | code | `.ex`, `.exs` |  |  |
| `Erlang` | code | `.erl`, `.hrl` |  |  |
| `Gleam` | code | `.gleam` |  |  |
| `Haskell` | code | `.hs` |  |  |
| `OCaml` | code | `.ml`, `.mli` |  |  |
| `F#` | code | `.fs`, `.fsx`, `.fsi` |  | `.fs` is mapped to F#, not Forth. |
| `Scheme` | code | `.scm`, `.ss` |  |  |
| `Common Lisp` | code | `.lisp`, `.cl` |  |  |
| `Fortran` | code | `.f`, `.f90`, `.f95` |  |  |
| `Ada` | code | `.adb`, `.ads` |  |  |
| `Pascal` | code | `.pas` |  |  |
| `COBOL` | code | `.cob`, `.cbl` |  |  |
| `Visual Basic` | code | `.vb` |  |  |
| `Shell` | code | `.sh`, `.bash`, `.zsh`, `.fish` |  |  |
| `PowerShell` | code | `.ps1`, `.psm1` |  |  |
| `Batch` | code | `.bat`, `.cmd` |  |  |
| `HTML` | code | `.html`, `.htm` |  |  |
| `CSS` | code | `.css` |  |  |
| `SCSS` | code | `.scss` |  |  |
| `Sass` | code | `.sass` |  |  |
| `Less` | code | `.less` |  |  |
| `GraphQL` | code | `.graphql`, `.gql` |  |  |
| `Protocol Buffers` | code | `.proto` |  |  |
| `Terraform` | code | `.tf`, `.tfvars` |  |  |
| `Nix` | code | `.nix` |  |  |
| `HCL` | code | `.hcl` |  |  |
| `Solidity` | code | `.sol` |  |  |
| `Dockerfile` | code |  | `Dockerfile`, `Containerfile` |  |
| `Makefile` | code |  | `Makefile`, `GNUmakefile` |  |
| `CMake` | code |  | `CMakeLists.txt` |  |
| `Procfile` | code |  | `Procfile` |  |
| `JSON` | data | `.json` |  |  |
| `YAML` | data | `.yaml`, `.yml` |  |  |
| `TOML` | data | `.toml` |  |  |
| `XML` | data | `.xml` |  |  |
| `INI` | data | `.ini`, `.cfg` |  |  |
| `CSV` | data | `.csv` |  |  |
| `SQL` | data | `.sql` |  |  |
| `Markdown` | docs | `.md` |  |  |
| `reStructuredText` | docs | `.rst` |  |  |
| `LaTeX` | docs | `.tex` |  |  |
| `AsciiDoc` | docs | `.adoc`, `.asciidoc` |  |  |
| `Org` | docs | `.org` |  |  |
