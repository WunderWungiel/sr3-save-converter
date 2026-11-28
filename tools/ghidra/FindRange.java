// Lists every reference into an address range, with the referencing function.
// Usage (headless postScript args): <out.json> <lo hex> <hi hex>   (hi exclusive)
// @category srtt-converter
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.util.*;

public class FindRange extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File out = new File(args[0]);
        Address lo = toAddr(args[1]), hi = toAddr(args[2]);
        ReferenceManager rm = currentProgram.getReferenceManager();
        List<String> rows = new ArrayList<>();
        AddressIterator it = rm.getReferenceDestinationIterator(new AddressSet(lo, hi.subtract(1)), true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Address target = it.next();
            for (Reference ref : rm.getReferencesTo(target)) {
                Address from = ref.getFromAddress();
                Function f = getFunctionContaining(from);
                rows.add(String.format("{\"offset\": %d, \"target\": \"%s\", \"ref_addr\": \"%s\", \"type\": \"%s\", \"function\": \"%s\"}",
                    target.subtract(lo), target, from, ref.getReferenceType(),
                    f == null ? "" : f.getEntryPoint().toString()));
            }
        }
        try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
            w.println("[");
            for (int i = 0; i < rows.size(); i++) w.println("  " + rows.get(i) + (i + 1 < rows.size() ? "," : ""));
            w.println("]");
        }
        println("FindRange: " + rows.size() + " reference(s) -> " + out);
    }
}
