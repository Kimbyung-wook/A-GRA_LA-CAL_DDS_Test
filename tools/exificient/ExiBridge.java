// EXIficient side of the EXI interoperability check (tools/exi_interop.py).
//
// Usage: java -cp "<exificient jars>" ExiBridge.java <encode|decode> <grammar.xsd> <in dir> <out dir>
//   encode: every *.xml in <in dir> -> <out dir>/<name>.exi
//   decode: every *.exi in <in dir> -> <out dir>/<name>.xml
// Options match dms/exi.py ExiCodec with the A-GRA Table 8-31 settings: schema-informed, strict,
// bit-packed (no compression), options in the header, no cookie.
// Per-file failures are written to <out dir>/<name>.err and do not stop the batch.

import com.siemens.ct.exi.core.CodingMode;
import com.siemens.ct.exi.core.EXIFactory;
import com.siemens.ct.exi.core.EncodingOptions;
import com.siemens.ct.exi.core.FidelityOptions;
import com.siemens.ct.exi.core.helpers.DefaultEXIFactory;
import com.siemens.ct.exi.grammars.GrammarFactory;
import com.siemens.ct.exi.main.api.sax.EXIResult;
import com.siemens.ct.exi.main.api.sax.EXISource;

import java.io.InputStream;
import java.io.OutputStream;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.nio.file.DirectoryStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

import javax.xml.parsers.SAXParserFactory;
import javax.xml.transform.Transformer;
import javax.xml.transform.TransformerFactory;
import javax.xml.transform.sax.SAXSource;
import javax.xml.transform.stream.StreamResult;

import org.xml.sax.InputSource;
import org.xml.sax.XMLReader;

public class ExiBridge {

    static EXIFactory factory(String xsd) throws Exception {
        EXIFactory f = DefaultEXIFactory.newInstance();
        f.setGrammars(GrammarFactory.newInstance().createGrammars(xsd));
        f.setFidelityOptions(FidelityOptions.createStrict());
        f.setCodingMode(CodingMode.BIT_PACKED);
        f.getEncodingOptions().setOption(EncodingOptions.INCLUDE_OPTIONS);
        return f;
    }

    static void encode(EXIFactory f, Path in, Path out) throws Exception {
        try (InputStream is = Files.newInputStream(in); OutputStream os = Files.newOutputStream(out)) {
            EXIResult result = new EXIResult(f);
            result.setOutputStream(os);
            SAXParserFactory spf = SAXParserFactory.newInstance();
            spf.setNamespaceAware(true);
            XMLReader reader = spf.newSAXParser().getXMLReader();
            reader.setContentHandler(result.getHandler());
            reader.parse(new InputSource(is));
        }
    }

    static void decode(EXIFactory f, Path in, Path out) throws Exception {
        try (InputStream is = Files.newInputStream(in); OutputStream os = Files.newOutputStream(out)) {
            EXISource source = new EXISource(f);
            Transformer t = TransformerFactory.newInstance().newTransformer();
            t.transform(new SAXSource(source.getXMLReader(), new InputSource(is)), new StreamResult(os));
        }
    }

    public static void main(String[] args) throws Exception {
        if (args.length != 4) {
            System.err.println("usage: ExiBridge <encode|decode> <grammar.xsd> <in dir> <out dir>");
            System.exit(2);
        }
        boolean enc = args[0].equals("encode");
        EXIFactory f = factory(args[1]);
        Path inDir = Paths.get(args[2]), outDir = Paths.get(args[3]);
        Files.createDirectories(outDir);
        int ok = 0, failed = 0;
        try (DirectoryStream<Path> files = Files.newDirectoryStream(inDir, enc ? "*.xml" : "*.exi")) {
            for (Path in : files) {
                String name = in.getFileName().toString();
                String stem = name.substring(0, name.lastIndexOf('.'));
                Path out = outDir.resolve(stem + (enc ? ".exi" : ".xml"));
                try {
                    if (enc) encode(f, in, out); else decode(f, in, out);
                    ok++;
                } catch (Exception e) {
                    Files.deleteIfExists(out);
                    StringWriter sw = new StringWriter();
                    e.printStackTrace(new PrintWriter(sw));
                    Files.writeString(outDir.resolve(stem + ".err"), sw.toString());
                    failed++;
                }
            }
        }
        System.out.println(args[0] + ": ok " + ok + ", failed " + failed);
    }
}
