// Label PSP import stubs, decompile net callers, dump call args + keyword strings.
// Args: <stubs.tsv> <outdir>
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.*;
import ghidra.program.model.address.*;
import ghidra.program.model.listing.*;
import ghidra.program.model.symbol.*;
import ghidra.program.model.pcode.*;
import ghidra.program.model.data.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;
import java.util.regex.*;

public class NetDump extends GhidraScript {
    Map<Address, String> stubName = new HashMap<>();
    Map<String, Address> nameStub = new HashMap<>();
    Map<Address, String> stubLib = new HashMap<>();

    @Override
    public void run() throws Exception {
        String[] a = getScriptArgs();
        Path out = Paths.get(a[1]);
        Files.createDirectories(out.resolve("decomp"));
        for (String line : Files.readAllLines(Paths.get(a[0]))) {
            String[] p = line.split("\t");
            Address ad = toAddr(Long.decode(p[0]));
            stubName.put(ad, p[1]); nameStub.put(p[1], ad); stubLib.put(ad, p[2]);
            Function f = getFunctionAt(ad);
            if (f == null) { disassemble(ad); f = createFunction(ad, p[1]); }
            if (f != null) f.setName(p[1], SourceType.IMPORTED);
            else createLabel(ad, p[1], true, SourceType.IMPORTED);
        }

        DecompInterface di = new DecompInterface();
        di.openProgram(currentProgram);
        PrintWriter calls = new PrintWriter(out.resolve("net_calls.tsv").toFile());
        calls.println("lib\tapi\tcallsite\tcaller_func\tcaller_entry\targs(a0..a7 const or ?)");
        Set<Function> netFuncs = new TreeSet<>(Comparator.comparing(Function::getEntryPoint));
        Map<Function, HighFunction> hfCache = new HashMap<>();

        for (Address stub : new TreeSet<>(stubName.keySet())) {
            String lib = stubLib.get(stub);
            if (!(lib.startsWith("sceNet") || lib.startsWith("sceWlan") || lib.equals("sceUtility"))) continue;
            for (Reference r : getReferencesTo(stub)) {
                Address from = r.getFromAddress();
                Function cf = getFunctionContaining(from);
                String args = "";
                if (cf != null) {
                    netFuncs.add(cf);
                    HighFunction hf = hfCache.computeIfAbsent(cf, f -> {
                        DecompileResults res = di.decompileFunction(f, 60, monitor);
                        return res.decompileCompleted() ? res.getHighFunction() : null;
                    });
                    if (hf != null) args = callArgs(hf, from);
                }
                calls.printf("%s\t%s\t%s\t%s\t%s\t%s\t%s%n", lib, stubName.get(stub), from,
                        cf == null ? "-" : cf.getName(), cf == null ? "-" : cf.getEntryPoint(), args,
                        r.getReferenceType().isCall() ? "" : "(" + r.getReferenceType() + ")");
            }
        }
        calls.close();

        // Decompile every net-related caller function to C
        for (Function f : netFuncs) {
            DecompileResults res = di.decompileFunction(f, 60, monitor);
            if (res.decompileCompleted())
                Files.writeString(out.resolve("decomp/" + f.getEntryPoint() + "_" + f.getName() + ".c"),
                        res.getDecompiledFunction().getC());
        }

        // Strings: all defined strings, keyword hits with xrefs
        Pattern kw = Pattern.compile("(?i)name|clan|head|face|camo|skin|loadout|weapon|primary|secondary|sidearm|gren|equip|kit|character|charact|player|host|join|lobby|room|game ?type|team|seal|terror|rank|chat|ready|kick|ping|password|bot|ai_|squad|soldier|uniform|outfit|helmet|mask|vest");
        PrintWriter sw = new PrintWriter(out.resolve("strings_keyword.tsv").toFile());
        PrintWriter all = new PrintWriter(out.resolve("strings_all.tsv").toFile());
        sw.println("addr\tstring\txref_funcs");
        DataIterator it = currentProgram.getListing().getDefinedData(true);
        int n = 0;
        while (it.hasNext()) {
            Data d = it.next();
            if (!(d.getValue() instanceof String)) continue;
            String s = ((String) d.getValue()).replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r");
            StringBuilder xr = new StringBuilder();
            for (Reference r : getReferencesTo(d.getAddress())) {
                Function f = getFunctionContaining(r.getFromAddress());
                xr.append(f == null ? r.getFromAddress().toString() : f.getEntryPoint() + ":" + f.getName()).append(' ');
            }
            all.printf("%s\t%s\t%s%n", d.getAddress(), s, xr);
            if (kw.matcher(s).find()) sw.printf("%s\t%s\t%s%n", d.getAddress(), s, xr);
            n++;
        }
        sw.close(); all.close();
        println("NetDump: strings=" + n + " netFuncs=" + netFuncs.size());
    }

    String callArgs(HighFunction hf, Address site) {
        Iterator<PcodeOpAST> ops = hf.getPcodeOps(site);
        while (ops.hasNext()) {
            PcodeOpAST op = ops.next();
            if (op.getOpcode() != PcodeOp.CALL) continue;
            StringBuilder sb = new StringBuilder();
            for (int i = 1; i < op.getNumInputs(); i++) {
                Varnode v = op.getInput(i);
                sb.append(i == 1 ? "" : ", ").append(describe(v, 0));
            }
            return sb.toString();
        }
        return "?";
    }

    String describe(Varnode v, int depth) {
        if (v == null) return "?";
        if (v.isConstant()) {
            long c = v.getOffset();
            String str = stringAt(c);
            return str != null ? String.format("0x%X\"%s\"", c, str) : String.format("0x%X", c);
        }
        if (v.isAddress()) return "[" + v.getAddress() + "]";
        PcodeOp def = v.getDef();
        if (def != null && depth < 3) {
            int oc = def.getOpcode();
            if (oc == PcodeOp.COPY || oc == PcodeOp.CAST || oc == PcodeOp.INT_ZEXT || oc == PcodeOp.INT_SEXT)
                return describe(def.getInput(0), depth + 1);
            if (oc == PcodeOp.PTRSUB || oc == PcodeOp.INT_ADD) {
                Varnode x = def.getInput(0), y = def.getInput(1);
                if (x.isConstant() && y.isConstant()) {
                    long c = x.getOffset() + y.getOffset();
                    String str = stringAt(c);
                    return String.format("0x%X", c) + (str != null ? "\"" + str + "\"" : "");
                }
                return describe(x, depth + 1) + "+" + describe(y, depth + 1);
            }
        }
        HighVariable h = v.getHigh();
        return h != null && h.getName() != null ? h.getName() : "?";
    }

    String stringAt(long off) {
        try {
            if (off < 0x08800000L || off > 0x09FFFFFFL) return null;
            Address ad = toAddr(off);
            byte[] b = getBytes(ad, 64);
            int len = 0;
            while (len < b.length && b[len] >= 0x20 && b[len] < 0x7f) len++;
            if (len >= 3 && (len == b.length || b[len] == 0)) return new String(b, 0, len);
        } catch (Exception e) { }
        return null;
    }
}
