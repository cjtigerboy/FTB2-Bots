// Decompile every function to sharded .c files (one shard per 0x10000 of address space).
// Args: <outdir> [startAddr] [endAddr]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class DecompAll extends GhidraScript {
    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        Path out = Paths.get(a[0]);
        Files.createDirectories(out);
        long lo = a.length > 1 ? Long.decode(a[1]) : 0L;
        long hi = a.length > 2 ? Long.decode(a[2]) : Long.MAX_VALUE;
        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        PrintWriter w = null;
        long shard = -1;
        int n = 0, bad = 0;
        FunctionIterator it = currentProgram.getFunctionManager().getFunctions(true);
        while (it.hasNext() && !monitor.isCancelled()) {
            Function f = it.next();
            long ea = f.getEntryPoint().getOffset();
            if (ea < lo || ea >= hi) continue;
            long s = ea >> 16;
            if (s != shard) {
                if (w != null) w.close();
                shard = s;
                w = new PrintWriter(new FileWriter(out.resolve(String.format("%04x.c", s)).toFile()));
            }
            DecompileResults res = di.decompileFunction(f, 60, monitor);
            w.printf("//@@ %08x %s size=%d%n", ea, f.getName(), f.getBody().getNumAddresses());
            if (res.decompileCompleted()) w.println(res.getDecompiledFunction().getC());
            else { w.println("// decompile failed"); bad++; }
            n++;
            if (n % 500 == 0) { w.flush(); println("decompiled " + n + " at " + f.getEntryPoint()); }
        }
        if (w != null) w.close();
        Files.writeString(out.resolve("done.txt"), "functions " + n + " failed " + bad + "\n");
    }
}
