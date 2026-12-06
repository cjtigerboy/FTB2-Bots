// Decompile the functions that reference the given strings (net object / app message names).
// Args: <outdir> <addr> [addr...]   (Ghidra addresses of the strings)
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class RegDump extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        Path out = Paths.get(a[0]);
        Files.createDirectories(out);
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        Set<Function> done = new HashSet<>();
        PrintWriter idx = new PrintWriter(new FileWriter(out.resolve("index.txt").toFile()));
        for (int i = 1; i < a.length; i++) {
            Address s = toAddr(Long.decode(a[i]));
            String str = "";
            try { Data dd = getDataAt(s); if (dd != null) str = String.valueOf(dd.getValue()); } catch (Exception e) {}
            for (Reference r : getReferencesTo(s)) {
                Function f = getFunctionContaining(r.getFromAddress());
                idx.printf("%s \"%s\" <- %s in %s%n", s, str, r.getFromAddress(), f == null ? "-" : f.getName() + "@" + f.getEntryPoint());
                if (f != null && done.add(f)) {
                    DecompileResults res = di.decompileFunction(f, 120, monitor);
                    if (res.decompileCompleted())
                        Files.writeString(out.resolve(f.getEntryPoint() + "_" + f.getName() + ".c"), res.getDecompiledFunction().getC());
                }
            }
        }
        idx.close();
    }
}
