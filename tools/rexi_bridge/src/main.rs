//! rexi side of the EXI interoperability check (tools/exi_interop.py).
//!
//! Usage: rexi_bridge <encode|decode> <grammar.xsd> <in dir> <out dir>
//!   encode: every *.xml in <in dir> -> <out dir>/<name>.exi
//!   decode: every *.exi in <in dir> -> <out dir>/<name>.xml
//! Options match dms/exi.py ExiCodec with the A-GRA Table 8-31 settings: schema-informed, strict,
//! bit-packed (no compression), options in the header, no cookie. The schema is compiled once.
//! Per-file failures are written to <out dir>/<name>.err and do not stop the batch.

use std::fs;
use std::path::Path;
use std::process::ExitCode;

use rexi_core::{DecodeLimits, ExiOptions, HeaderConfig};
use rexi_xml::{decode_to_xml_with_limits, encode_xml};

fn main() -> ExitCode {
    let args: Vec<String> = std::env::args().skip(1).collect();
    if args.len() != 4 || !(args[0] == "encode" || args[0] == "decode") {
        eprintln!("usage: rexi_bridge <encode|decode> <grammar.xsd> <in dir> <out dir>");
        return ExitCode::from(2);
    }
    let encode = args[0] == "encode";
    let xsd = Path::new(&args[1]);
    let tables = match rexi_schema::compile_files(&[xsd]) {
        Ok(t) => t,
        Err(e) => {
            eprintln!("schema compilation failed: {e}");
            return ExitCode::from(1);
        }
    };
    let options = ExiOptions::strict();
    let header = HeaderConfig::default().with_cookie(false).with_include_options(true);
    let (in_dir, out_dir) = (Path::new(&args[2]), Path::new(&args[3]));
    if let Err(e) = fs::create_dir_all(out_dir) {
        eprintln!("cannot create {}: {e}", out_dir.display());
        return ExitCode::from(1);
    }
    let want = if encode { "xml" } else { "exi" };
    let mut entries: Vec<_> = match fs::read_dir(in_dir) {
        Ok(rd) => rd.filter_map(Result::ok).map(|e| e.path())
            .filter(|p| p.extension().is_some_and(|x| x == want)).collect(),
        Err(e) => {
            eprintln!("cannot read {}: {e}", in_dir.display());
            return ExitCode::from(1);
        }
    };
    entries.sort();
    let (mut ok, mut failed) = (0u32, 0u32);
    for input in entries {
        let stem = input.file_stem().unwrap().to_string_lossy().to_string();
        let result: Result<Vec<u8>, String> = fs::read(&input).map_err(|e| e.to_string()).and_then(|data| {
            if encode {
                encode_xml(&data, &tables, options.clone(), header).map_err(|e| e.to_string())
            } else {
                decode_to_xml_with_limits(data.as_slice(), &tables, Some(options.clone()), DecodeLimits::default())
                    .map(String::into_bytes)
                    .map_err(|e| e.to_string())
            }
        });
        let out = out_dir.join(format!("{stem}.{}", if encode { "exi" } else { "xml" }));
        match result.and_then(|bytes| fs::write(&out, bytes).map_err(|e| e.to_string())) {
            Ok(()) => ok += 1,
            Err(e) => {
                let _ = fs::remove_file(&out);
                let _ = fs::write(out_dir.join(format!("{stem}.err")), e);
                failed += 1;
            }
        }
    }
    println!("{}: ok {ok}, failed {failed}", args[0]);
    ExitCode::SUCCESS
}
