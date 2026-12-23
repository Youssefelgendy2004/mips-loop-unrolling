// Prints the MARS 4.5 symbol table (address and label) of one assembly file.
// Build: javac --release 8 -cp Mars45.jar MarsSymbols.java
// Run:   java -cp Mars45.jar:. MarsSymbols program.asm
import java.util.ArrayList;
import mars.Globals;
import mars.MIPSprogram;
import mars.assembler.Symbol;

public class MarsSymbols {
    public static void main(String[] args) throws Exception {
        Globals.initialize(false);
        MIPSprogram program = new MIPSprogram();
        ArrayList<String> files = new ArrayList<String>();
        files.add(args[0]);
        ArrayList toAssemble = program.prepareFilesForAssembly(files, args[0], null);
        program.assemble(toAssemble, true, false);
        print(program.getLocalSymbolTable().getAllSymbols());
        print(Globals.symbolTable.getAllSymbols());
    }

    private static void print(ArrayList symbols) {
        for (Object o : symbols) {
            Symbol s = (Symbol) o;
            System.out.printf("0x%08x %s%n", s.getAddress(), s.getName());
        }
    }
}
