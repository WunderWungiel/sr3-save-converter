// Decompiles the functions containing the given addresses into <out_dir>/<entry>.c (local reading only; never commit).
// Usage (headless postScript args): <out_dir> <addr>...
// @category srtt-converter
import ghidra.app.decompiler.*;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.listing.Function;
import java.io.*;

public class Decompile extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] args = getScriptArgs();
        File dir = new File(args[0]);
        dir.mkdirs();
        DecompInterface ifc = new DecompInterface();
        ifc.openProgram(currentProgram);
        for (int i = 1; i < args.length; i++) {
            Function f = getFunctionContaining(toAddr(args[i]));
            if (f == null) f = createFunction(toAddr(args[i]), null);
            if (f == null) { println("Decompile: no function at " + args[i]); continue; }
            DecompileResults r = ifc.decompileFunction(f, 120, monitor);
            File out = new File(dir, f.getEntryPoint() + ".c");
            try (PrintWriter w = new PrintWriter(new FileWriter(out))) {
                w.println("// " + f.getName() + " @ " + f.getEntryPoint());
                w.println(r.decompileCompleted() ? r.getDecompiledFunction().getC() : "// failed: " + r.getErrorMessage());
            }
            println("Decompile: " + f.getEntryPoint() + " -> " + out);
        }
        ifc.dispose();
    }
}
