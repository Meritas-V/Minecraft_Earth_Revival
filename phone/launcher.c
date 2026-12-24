// The Python program for the phone. Lies in the app as lib/arm64-v8a/libearthpy.so, because Android only lets an app start programs from there.
extern int Py_BytesMain(int argc, char **argv);
int main(int argc, char **argv) { return Py_BytesMain(argc, argv); }
