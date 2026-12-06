// Walk callers of given functions up N levels; decompile each caller; print call-site args.
// Args: <outfile> <depth> <addr> [addr...]
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.pcode.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

public class CallTree extends GhidraScript {
    DecompInterface di;
    PrintWriter out;
    Set<Address> seen = new HashSet<>();
    Path decompDir;

    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        out = new PrintWriter(new FileWriter(a[0]));
        decompDir = Paths.get(a[0]).getParent().resolve("decomp");
        int depth = Integer.parseInt(a[1]);
        di = new DecompInterface();
        di.openProgram(currentProgram);
        for (int i = 2; i < a.length; i++) walk(toAddr(Long.decode(a[i])), depth, "");
        out.close();
    }

    void walk(Address target, int depth, String ind) throws Exception {
        Function tf = getFunctionAt(target);
        out.println(ind + target + " " + (tf == null ? "?" : tf.getName()));
        if (depth == 0 || !seen.add(target)) return;
        for (Reference r : getReferencesTo(target)) {
            Address from = r.getFromAddress();
            Function cf = getFunctionContaining(from);
            if (cf == null) { out.println(ind + "  <- " + from + " (" + r.getReferenceType() + ", no func)"); continue; }
            DecompileResults res = di.decompileFunction(cf, 60, monitor);
            String args = "?";
            if (res.decompileCompleted()) {
                Path p = decompDir.resolve(cf.getEntryPoint() + "_" + cf.getName() + ".c");
                if (!Files.exists(p)) Files.writeString(p, res.getDecompiledFunction().getC());
                Iterator<PcodeOpAST> ops = res.getHighFunction().getPcodeOps(from);
                while (ops.hasNext()) {
                    PcodeOpAST op = ops.next();
                    if (op.getOpcode() != PcodeOp.CALL) continue;
                    StringBuilder sb = new StringBuilder();
                    for (int i = 1; i < op.getNumInputs(); i++) {
                        Varnode v = op.getInput(i);
                        sb.append(i > 1 ? ", " : "").append(v.isConstant() ? String.format("0x%X", v.getOffset())
                                : v.getHigh() != null ? v.getHigh().getName() : "?");
                    }
                    args = sb.toString();
                }
            }
            out.println(ind + "  <- " + from + " in " + cf.getName() + " @" + cf.getEntryPoint() + " args(" + args + ")"
                    + (r.getReferenceType().isCall() ? "" : " [" + r.getReferenceType() + "]"));
            walk(cf.getEntryPoint(), depth - 1, ind + "    ");
        }
    }
}
