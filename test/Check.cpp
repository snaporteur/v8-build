// Checks what the scripts of the embedding application need from V8. Ends with 1 when something is wrong.
#include <libplatform/libplatform.h>
#include <v8.h>

#include <atomic>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <memory>
#include <string>
#include <string_view>
#include <thread>

namespace
{
int failures = 0;

void check(const char* what, bool right)
{
    std::printf("%-58s %s\n", what, right ? "ok" : "WRONG");
    failures += right ? 0 : 1;
}

/// Counts what it gives. It inherits from a class of V8, which needs the RTTI of V8.
class CountingAllocator : public v8::ArrayBuffer::Allocator
{
public:
    void* Allocate(size_t size) override { return ++count, m_inside->Allocate(size); }
    void* AllocateUninitialized(size_t size) override { return ++count, m_inside->AllocateUninitialized(size); }
    void Free(void* data, size_t size) override { m_inside->Free(data, size); }
    int count = 0;

private:
    std::unique_ptr<v8::ArrayBuffer::Allocator> m_inside{NewDefaultAllocator()};
};

v8::Local<v8::String> text(v8::Isolate* isolate, std::string_view value)
{
    return v8::String::NewFromUtf8(isolate, value.data(), v8::NewStringType::kNormal, static_cast<int>(value.size()))
        .ToLocalChecked();
}

/// What the script gives, as a text, or its error with its line.
std::string run(v8::Isolate* isolate, v8::Local<v8::Context> context, std::string_view source)
{
    v8::TryCatch caught(isolate);
    v8::ScriptOrigin origin(text(isolate, "check.js"));
    v8::Local<v8::Script> script;
    v8::Local<v8::Value> result;
    if (!v8::Script::Compile(context, text(isolate, source), &origin).ToLocal(&script) ||
        !script->Run(context).ToLocal(&result))
    {
        if (caught.HasTerminated())
            return "terminated";
        const int line = caught.Message()->GetLineNumber(context).FromMaybe(0);
        return "line " + std::to_string(line) + ": " + *v8::String::Utf8Value(isolate, caught.Exception());
    }
    return *v8::String::Utf8Value(isolate, result);
}

/// Every import gives the module "age", as the one of the engine will.
v8::MaybeLocal<v8::Module> findModule(v8::Local<v8::Context> context, v8::Local<v8::String>,
                                      v8::Local<v8::FixedArray>, v8::Local<v8::Module>)
{
    v8::Isolate* isolate = v8::Isolate::GetCurrent();
    v8::ScriptOrigin origin(text(isolate, "age"), 0, 0, false, -1, {}, false, false, true);
    v8::ScriptCompiler::Source source(text(isolate, "export class GameScript { step() { return 0; } }"), origin);
    v8::Local<v8::Module> module;
    if (!v8::ScriptCompiler::CompileModule(isolate, &source).ToLocal(&module) ||
        !module->InstantiateModule(context, findModule).FromMaybe(false))
        return {};
    return module;
}

bool runModule(v8::Isolate* isolate, v8::Local<v8::Context> context)
{
    v8::ScriptOrigin origin(text(isolate, "game.js"), 0, 0, false, -1, {}, false, false, true);
    v8::ScriptCompiler::Source source(text(isolate, R"(
        import { GameScript } from "age";
        export class Score extends GameScript { #total = 41; step() { return ++this.#total; } }
        globalThis.score = new Score().step();
    )"), origin);
    v8::Local<v8::Module> module;
    return v8::ScriptCompiler::CompileModule(isolate, &source).ToLocal(&module) &&
           module->InstantiateModule(context, findModule).FromMaybe(false) && !module->Evaluate(context).IsEmpty() &&
           module->GetStatus() == v8::Module::kEvaluated;
}

void checkAll(v8::Isolate* isolate, CountingAllocator& allocator)
{
    const v8::Isolate::Scope isolateScope(isolate);
    const v8::HandleScope handles(isolate);
    isolate->SetMicrotasksPolicy(v8::MicrotasksPolicy::kExplicit);
    v8::Local<v8::Context> server = v8::Context::New(isolate);
    v8::Local<v8::Context> client = v8::Context::New(isolate);
    {
        const v8::Context::Scope scope(server);
        check("a script runs", run(isolate, server, "[1, 2, 3].map(x => x * 2).join()") == "2,4,6");
        check("an error gives its line", run(isolate, server, "\n\nthrow new Error('no')") == "line 3: Error: no");
        check("a module imports a class and extends it",
              runModule(isolate, server) && run(isolate, server, "score") == "42");

        run(isolate, server, "var done = false; (async () => { await null; done = true; })()");
        const bool before = run(isolate, server, "done") == "false";
        isolate->PerformMicrotaskCheckpoint();
        check("await goes on only when the engine says so", before && run(isolate, server, "done") == "true");

        v8::Local<v8::ArrayBuffer> buffer = v8::ArrayBuffer::New(isolate, 4000 * sizeof(float));
        auto* block = static_cast<float*>(buffer->Data());
        block[7] = 1.5f;
        server->Global()->Set(server, text(isolate, "block"), v8::Float32Array::New(buffer, 0, 4000)).Check();
        run(isolate, server, "block[7] *= 2");
        check("C++ and the script share a block of memory", block[7] == 3.0f && allocator.count > 0);

        // An endless loop, cut from another thread. It runs long enough for the optimizing compiler to take it.
        std::atomic<bool> stopped = false;
        std::thread guard([&] {
            std::this_thread::sleep_for(std::chrono::milliseconds(1000));
            isolate->TerminateExecution();
            stopped = true;
        });
        const std::string ended = run(isolate, server, "(() => { while (true) {} })()");
        guard.join();
        isolate->CancelTerminateExecution();
        check("an endless loop is cut", ended == "terminated" && stopped);
        check("the next script runs after it", run(isolate, server, "1 + 1") == "2");
    }
    const v8::Context::Scope scope(client);
    check("another context does not see the first", run(isolate, client, "typeof score") == "undefined");
}
} // namespace

int main()
{
    const std::unique_ptr<v8::Platform> platform = v8::platform::NewDefaultPlatform();
    v8::V8::InitializePlatform(platform.get());
    v8::V8::Initialize();
    std::printf("V8 %s\n", v8::V8::GetVersion());

    CountingAllocator allocator;
    v8::Isolate::CreateParams parameters;
    parameters.array_buffer_allocator = &allocator;
    v8::Isolate* isolate = v8::Isolate::New(parameters);
    checkAll(isolate, allocator);
    isolate->Dispose();
    v8::V8::Dispose();
    v8::V8::DisposePlatform();
    return failures == 0 ? 0 : 1;
}
