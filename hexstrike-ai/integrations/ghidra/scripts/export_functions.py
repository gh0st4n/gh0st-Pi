# Ghidra post script: export function metadata as JSON.
# Runs inside Ghidra's Jython interpreter (Ghidra 10+ / 11+).
import json

from ghidra.program.model.listing import Function


def export(output_path):
    program = currentProgram
    listing = program.getListing()
    function_manager = program.getFunctionManager()
    functions = []
    iterator = function_manager.getFunctions(True)
    while iterator.hasNext():
        function = iterator.next()
        entry = function.getEntryPoint()
        functions.append(
            {
                "name": function.getName(),
                "entry": str(entry),
                "size": int(function.getBody().getNumAddresses()),
                "is_external": bool(function.isExternal()),
                "is_thunk": bool(function.isThunk()),
                "parameter_count": int(function.getParameterCount()),
                "return_type": str(function.getReturnType()),
                "calling_convention": str(function.getCallingConventionName()),
            }
        )
    payload = {
        "program": program.getName(),
        "language": str(program.getLanguageID()),
        "image_base": str(program.getImageBase()),
        "function_count": len(functions),
        "functions": functions,
    }
    handle = open(output_path, "w")
    try:
        json.dump(payload, handle)
    finally:
        handle.close()
    print("HexStrike export wrote %d functions to %s" % (len(functions), output_path))


arguments = getScriptArgs()
if len(arguments) < 1:
    printerr("export_functions.py needs an output path argument")
else:
    export(arguments[0])
