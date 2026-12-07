// Reference Restricted Character Sets from EXIficient, used to check dms/exi_rcs.py.
//
// Usage: java -cp "<exificient jars>" RcsDump.java <patterns file> <out file>
//   <patterns file>: one XML Schema pattern per line, base64 of its UTF-8 bytes (patterns may hold newlines)
//   <out file>: one line per pattern: "*" when the pattern allows every XML character,
//               otherwise the code points of the restricted set, sorted and space separated,
//               or "! <error>" when EXIficient cannot parse the pattern

import com.siemens.ct.exi.grammars.regex.EXIRegularExpression;

import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.TreeSet;

public class RcsDump {
    public static void main(String[] args) throws Exception {
        List<String> out = new ArrayList<>();
        for (String line : Files.readAllLines(Paths.get(args[0]), StandardCharsets.UTF_8)) {
            String pattern = new String(Base64.getDecoder().decode(line.trim()), StandardCharsets.UTF_8);
            EXIRegularExpression re;
            try {
                re = new EXIRegularExpression(pattern);
            } catch (RuntimeException e) {
                out.add("! " + e);  // EXIficient cannot parse the pattern
                continue;
            }
            if (re.isEntireSetOfXMLCharacters()) {
                out.add("*");
            } else {
                StringBuilder sb = new StringBuilder();
                for (int cp : new TreeSet<>(re.getCodePoints())) {
                    if (sb.length() > 0) sb.append(' ');
                    sb.append(cp);
                }
                out.add(sb.toString());
            }
        }
        Files.write(Paths.get(args[1]), out, StandardCharsets.UTF_8);
    }
}
