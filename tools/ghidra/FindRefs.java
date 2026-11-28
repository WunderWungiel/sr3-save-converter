// Lists functions that reference given string literals (substring match) or imported/external symbols.
// Usage (headless postScript args): <out.json> <needle>...   A needle "@<hex addr>" lists references to that address.
// @category srtt-converter
import ghidra.app.script.GhidraScript;
import ghidra.program.model.data.StringDataInstance;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.address.*;
import java.io.*;
import java.util.*;

public class FindRefs extends GhidraScript {
    private final List<String> rows = new ArrayList<>();

    private static String esc(String s) {
        StringBuilder b = new StringBuilder();
        for (char c : s.toCharArray()) {
            if (c == '"' || c == '\\') b.append('\\').append(c);
            else if (c < 0x20) b.append(String.format("\\u%04x", (int) c));
            else b.append(c);
        }
        return b.toString();
    }

    private void addRefs(String needle, String match, Address target) {
        for (Reference ref : getReferencesTo(target)) {
            Address from = ref.getFromAddress();
            Function f = getFunctionContaining(from);
            rows.add(String.format("{\"needle\": \"%s\", \"match\": \"%s\", \"target\": \"%s\", \"ref_addr\": \"%s\", \"function\": \"%s\", \"function_addr\": \"%s\"}",
                esc(needle), esc(match), target, from,
                f == null ? "" : esc(f.getName()), f == null ? "" : f.getEntryPoint().toString()));
        }
    }

    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File out = new File(args[0]);
        List<String> needles = Arrays.asList(args).subList(1, args.length);
        Listing listing = currentProgram.getListing();
        DataIterator it = listing.getDefinedData(true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Data d = it.next();
            if (!d.hasStringValue()) continue;
            String value = StringDataInstance.getStringDataInstance(d).getStringValue();
            if (value == null) continue;
            for (String n : needles) if (value.contains(n)) addRefs(n, value, d.getAddress());
        }
        SymbolTable st = currentProgram.getSymbolTable();
        for (String n : needles) {
            if (n.startsWith("@")) { addRefs(n, n, toAddr(n.substring(1))); continue; }
            for (Symbol s : st.getSymbols(n)) {
                addRefs(n, s.getName(true), s.getAddress());
                // Thunks and IAT pointers: follow references to anything that references the external.
                if (s.isExternal()) for (Reference r : getReferencesTo(s.getAddress())) addRefs(n, s.getName(true) + " via", r.getFromAddress());
            }
        }
        try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
            w.println("[");
            for (int i = 0; i < rows.size(); i++) w.println("  " + rows.get(i) + (i + 1 < rows.size() ? "," : ""));
            w.println("]");
        }
        println("FindRefs: " + rows.size() + " reference(s) -> " + out);
    }
}
