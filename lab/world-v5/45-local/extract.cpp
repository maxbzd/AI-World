// Build against the *matching* llama.cpp release. Emits transient final states
// and 3 unmodified logits, not a model or a checkpoint.
#include "llama.h"
#include <array>
#include <iomanip>
#include <iostream>
#include <string>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    ggml_backend_load_all_from_path(argv[2]);
    llama_backend_init();
    auto p = llama_model_default_params();
    p.n_gpu_layers = 0;
    p.use_extra_bufts = false;
    auto *model = llama_model_load_from_file(argv[1], p);
    if (!model) return 3;
    const auto *vocab = llama_model_get_vocab(model);
    const auto width = llama_model_n_embd_out(model);
    auto c = llama_context_default_params();
    c.n_ctx = c.n_batch = 256;
    c.n_ubatch = 128;
    c.n_threads = c.n_threads_batch = 2;
    c.embeddings = true;
    c.pooling_type = LLAMA_POOLING_TYPE_NONE;
    auto *ctx = llama_init_from_model(model, c);
    if (!ctx || width <= 0) return 4;
    std::array<llama_token, 3> ids{};
    for (int k = 0; k < 3; ++k) {
        const char letter = 'A' + k;
        if (llama_tokenize(vocab, &letter, 1, &ids[k], 1, false, false) != 1) return 5;
    }
    std::string line;
    auto *batch = llama_batch_ext_init(ctx);
    if (!batch) return 6;
    std::array<llama_token, 256> tokens{};
    while (std::getline(std::cin, line)) {
        std::string prompt = "<|im_start|>system\nВыбери прямо выраженное желание. A — наёмная работа; B — собственный бизнес; C — занятие без заработка. Только латинская буква.<|im_end|>\n<|im_start|>user\n"
            + line + "<|im_end|>\n<|im_start|>assistant\n";
        const int n = llama_tokenize(vocab, prompt.data(), prompt.size(), tokens.data(), tokens.size(), false, true);
        if (n <= 0 || n > 256) return 6;
        llama_memory_clear(llama_get_memory(ctx), true);
        llama_batch_ext_clear(batch);
        for (int i = 0; i < n; ++i) {
            const int row = llama_batch_ext_add_token(batch, 0, tokens[i]);
            const llama_pos position = i;
            if (row < 0 || !llama_batch_ext_set_pos(batch, row, &position)
                    || !llama_batch_ext_set_output_logits(batch, row, true)) return 7;
        }
        if (llama_process(ctx, LLAMA_PROCESS_TYPE_DECODE, batch) != 0) return 7;
        const auto *h = llama_get_embeddings_ith(ctx, -1);
        const auto *z = llama_get_logits_ith(ctx, -1);
        if (!h || !z) return 8;
        std::cout << std::setprecision(9);
        for (int k : ids) std::cout << z[k] << ' ';
        for (int k = 0; k < width; ++k) std::cout << h[k] << (k + 1 == width ? '\n' : ' ');
        std::cout.flush();
    }
    llama_batch_ext_free(batch);
    llama_free(ctx);
    llama_model_free(model);
    llama_backend_free();
}
