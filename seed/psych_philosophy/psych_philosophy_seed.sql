-- 心理/哲学/情感语料播种（幂等，可重复执行）
-- 生成：tools/seed_psych_philosophy.py；源数据：seed/psych_philosophy/psych_philosophy_corpus.json
BEGIN;

-- 哲学 · 苏格拉底与苏格拉底式提问：认识你自己
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '1d02c02b-9d72-52dc-8a7a-a8c613c92a04', 'psych_philosophy', 'REFERENCE', '苏格拉底与苏格拉底式提问：认识你自己', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    'e4729a6bf67456fec1a0c83cb014c49022b65ee52393a2ccc6cd16549287b805', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_socrates',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["苏格拉底", "苏格拉底式提问", "认识你自己", "反讽", "产婆术", "无知之知", "Socrates"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_socrates'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'ef0a2865-eae4-53d4-95bb-c9f4ad239d6c', '1d02c02b-9d72-52dc-8a7a-a8c613c92a04', 'psych_philosophy', '苏格拉底与苏格拉底式提问：认识你自己', 'psych_philosophy/phil_socrates.md',
    'text/markdown', '.md', 'e4729a6bf67456fec1a0c83cb014c49022b65ee52393a2ccc6cd16549287b805', decode('2320e88b8fe6a0bce68b89e5ba95e4b88ee88b8fe6a0bce68b89e5ba95e5bc8fe68f90e997aeefbc9ae8aea4e8af86e4bda0e887aae5b7b10a0ae88b8fe6a0bce68b89e5ba95efbc88e5898d343639e28093e5898d333939efbc8ce99b85e585b8efbc89e6b2a1e69c89e79599e4b88be89197e4bd9cefbc8ce585b6e6809de683b3e7bb8fe69f8fe68b89e59bbee5afb9e8af9de5bd95e6b581e4bca0e38082e4bb96e887aae7a7b0e58faae79fa5e98193e887aae5b7b1e697a0e79fa5efbc8ce5aea3e7a7b0e7a59ee8b095e8afb4e79a84e3808ce69c80e699bae685a7e3808de698afe5afb9e79fa5e8af86e79a84e8b0a6e58d91e38082e4bb96e5ae9ee8b7b5e4b8a4e7a78de696b9e6b395efbc9a0a2d20e58f8de8aebdefbc886569726f6e656961efbc89efbc9ae58187e8a385e4b88de68782efbc8ce8afb7e5afb9e696b9e5ae9ae4b989efbc88e5a682e3808ce4bb80e4b988e698afe58b87e695a2e3808defbc89efbc8ce5868de68c87e587bae5afb9e696b9e5ae9ae4b989e4b8ade79a84e79f9be79bbeefbc8ce4bdbfe585b6e689bfe8aea4e697a0e79fa5efbc9b0a2d20e4baa7e5a986e69cafefbc886d6169657574696373efbc89efbc9ae5838fe68ea5e7949fe5a986e4b880e6a0b7e9809ae8bf87e8bf9ee7bbade8bfbde997aee5b8aee58aa9e5afb9e696b9e887aae5b7b1e3808ce7949fe587bae3808de7bb93e8aebaefbc8ce8808ce99d9ee79bb4e68ea5e7bb99e7ad94e6a188e380820a0ae585b8e59e8be8bfbde997aee993beefbc9ae4bda0e8afb458e698af5920e2869220e4bd86e6a188e4be8b5ae9878c58e4b88de698af5920e2869220e982a3e4bda0e79a84e5ae9ae4b989e99c80e8a681e4bfaee6ada320e2869220e4bfaee6ada3e5908ee698afe590a6e4bb8de69c89e58f8de4be8befbc9fe5beaae78eafe980bce8bf91e69bb4e7b2bee7a1aee79a84e5ae9ae4b989e38082e5beb7e5b094e69690e7a59ee8b095e3808ce8aea4e8af86e4bda0e887aae5b7b1e3808defbc88ceb3cebde1bfb6ceb8ceb920cf83ceb5ceb1cf85cf84cf8ccebdefbc89e8a2abe4bb96e8a7a3e8afbbe4b8baefbc9ae69caae7bb8fe5aea1e8a786e79a84e4babae7949fe4b88de580bce5be97e8bf87efbc88e3808ae794b3e8bea9e7af87e3808befbc89e380820a0ae5ba94e794a8efbc9ae8aea8e8aebae58da1e4bd8fe697b6efbc8ce4b88de997aee3808ce7ad94e6a188e698afe4bb80e4b988e3808de8808ce997aee3808ce4bda0e794a8e79a84e8bf99e4b8aae8af8de588b0e5ba95e68c87e4bb80e4b988e3808de3808ce69c89e6b2a1e69c89e58f8de4be8be3808de3808ce5a682e69e9ce58f8de8bf87e69da5e68890e7ab8be4bc9ae6808ee6a0b7e3808defbc9be99da2e5afb9e69d83e5a881e7bb93e8aebae58588e8bfbde997aee585b6e4be9de68daee380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae79fa5e8af86e5a29ee995bfe4be9de8b596e3808ce69ab4e99cb2e79f9be79bbee28692e4bfaee6ada3e5ae9ae4b989e3808de79a84e5beaae78eafefbc88656c656e6368757320e58f8de9a9b3e6b395efbc89e38082e689bfe8aea4e697a0e79fa5efbc88e8aea4e79fa5e8b0a6e9808aefbc89e698afe5ada6e4b9a0e79a84e5898de68f90e28094e28094e59bbae5ae88e887aae6b4bde79a84e99499e8a789e4bc9ae998bbe696ade4bfaee6ada3efbc9be68f90e997aee6af94e8aeb2e68e88e69bb4e883bde4bf83e8bf9be6b7b1e5b182e79086e8a7a3efbc8ce59ba0e4b8bae5a48de8bfb0e4b88ee6a380e7b4a2e5bc8fe6809de88083efbc8874657374696e6720656666656374efbc89e4bdbfe79fa5e8af86e8a2abe4b8bbe58aa8e9878de69e84e8808ce99d9ee8a2abe58aa8e68ea5e694b6e380820a', 'hex'),
    1389, 520,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_socrates'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '67493633-fe12-5f46-917e-ae5ee7937f72', 'ef0a2865-eae4-53d4-95bb-c9f4ad239d6c', '1d02c02b-9d72-52dc-8a7a-a8c613c92a04', 'psych_philosophy', 0, '哲学·苏格拉底与苏格拉底式提问：认识你自己',
    NULL, NULL, 0, 386,
    '# 苏格拉底与苏格拉底式提问：认识你自己

苏格拉底（前469–前399，雅典）没有留下著作，其思想经柏拉图对话录流传。他自称只知道自己无知，宣称神谕说的「最智慧」是对知识的谦卑。他实践两种方法：
- 反讽（eironeia）：假装不懂，请对方定义（如「什么是勇敢」），再指出对方定义中的矛盾，使其承认无知；
- 产婆术（maieutics）：像接生婆一样通过连续追问帮助对方自己「生出」结论，而非直接给答案。

典型追问链：你说X是Y → 但案例Z里X不是Y → 那你的定义需要修正 → 修正后是否仍有反例？循环逼近更精确的定义。德尔斐神谕「认识你自己」（γνῶθι σεαυτόν）被他解读为：未经审视的人生不值得过（《申辩篇》）。

应用：讨论卡住时，不问「答案是什么」而问「你用的这个词到底指什么」「有没有反例」「如果反过来成立会怎样」；面对权威结论先追问其依据。', '# 苏格拉底与苏格拉底式提问：认识你自己

苏格拉底（前469–前399，雅典）没有留下著作，其思想经柏拉图对话录流传。他自称只知道自己无知，宣称神谕说的「最智慧」是对知识的谦卑。他实践两种方法：
- 反讽（eironeia）：假装不懂，请对方定义（如「什么是勇敢」），再指出对方定义中的矛盾，使其承认无知；
- 产婆术（maieutics）：像接生婆一样通过连续追问帮助对方自己「生出」结论，而非直接给答案。

典型追问链：你说X是Y → 但案例Z里X不是Y → 那你的定义需要修正 → 修正后是否仍有反例？循环逼近更精确的定义。德尔斐神谕「认识你自己」（γνῶθι σεαυτόν）被他解读为：未经审视的人生不值得过（《申辩篇》）。

应用：讨论卡住时，不问「答案是什么」而问「你用的这个词到底指什么」「有没有反例」「如果反过来成立会怎样」；面对权威结论先追问其依据。
苏格拉底 苏格拉底式提问 认识你自己 反讽 产婆术 无知之知 Socrates', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_socrates',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '苏格拉底', '苏格拉底式提问', '认识你自己', '反讽', '产婆术', '无知之知', 'Socrates']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '262772d4-a99f-590b-b09a-f90afdb118c6', 'ef0a2865-eae4-53d4-95bb-c9f4ad239d6c', '1d02c02b-9d72-52dc-8a7a-a8c613c92a04', 'psych_philosophy', 1, '原理',
    NULL, NULL, 388, 520,
    '## 原理

原理：知识增长依赖「暴露矛盾→修正定义」的循环（elenchus 反驳法）。承认无知（认知谦逊）是学习的前提——固守自洽的错觉会阻断修正；提问比讲授更能促进深层理解，因为复述与检索式思考（testing effect）使知识被主动重构而非被动接收。', '## 原理

原理：知识增长依赖「暴露矛盾→修正定义」的循环（elenchus 反驳法）。承认无知（认知谦逊）是学习的前提——固守自洽的错觉会阻断修正；提问比讲授更能促进深层理解，因为复述与检索式思考（testing effect）使知识被主动重构而非被动接收。
苏格拉底 苏格拉底式提问 认识你自己 反讽 产婆术 无知之知 Socrates', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_socrates',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '苏格拉底', '苏格拉底式提问', '认识你自己', '反讽', '产婆术', '无知之知', 'Socrates']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 孔子：仁、礼与恕道
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'b4294f37-d0a2-56aa-ac9a-2ed915b48741', 'psych_philosophy', 'REFERENCE', '孔子：仁、礼与恕道', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    'f92fc4394ca8485569cbffe57afdb4cad02f10473d6be5a6e3eba795759d9ddf', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_confucius',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["孔子", "儒家", "仁", "礼", "恕", "己所不欲勿施于人", "克己复礼", "论语", "Confucius"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_confucius'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '69ccd248-0867-5ca6-9418-7e982664bd89', 'b4294f37-d0a2-56aa-ac9a-2ed915b48741', 'psych_philosophy', '孔子：仁、礼与恕道', 'psych_philosophy/phil_confucius.md',
    'text/markdown', '.md', 'f92fc4394ca8485569cbffe57afdb4cad02f10473d6be5a6e3eba795759d9ddf', decode('2320e5ad94e5ad90efbc9ae4bb81e38081e7a4bce4b88ee68195e981930a0ae5ad94e5ad90efbc88e5898d353531e28093e5898d343739efbc89e4bba5e3808ce4bb81e3808de4b8bae58685e59ca8e6a0b8e5bf83e38081e4bba5e3808ce7a4bce3808de4b8bae5a496e59ca8e8a784e88c83efbc9a0a2d20e4bb81efbc9de788b1e4babaefbc88e3808ae8aebae8afadc2b7e9a29ce6b88ae3808be3808ce6a88ae8bf9fe997aee4bb81e38082e5ad90e69bb0efbc9ae788b1e4babae3808defbc89efbc8ce5ae9ee8b7b5e8b7afe5be84e698afe3808ce5bfa0e68195e3808defbc9ae5bfa0efbc9de5b0bde5b7b1efbc8ce68195efbc9de3808ce5b7b1e68980e4b88de6acb2efbc8ce58bbfe696bde4ba8ee4babae3808defbc88e3808ae8aebae8afadc2b7e58dabe781b5e585ace3808befbc9be58fa6e8a781e3808ae585ace586b6e995bfe3808be3808ce68891e4b88de6acb2e4babae4b98be58aa0e8afb8e68891e4b99fefbc8ce590bee4baa6e6acb2e697a0e58aa0e8afb8e4babae3808defbc89efbc9b0a2d20e7a4bcefbc9de591a8e4bba3e7a4bce4b990e4bbaae5bc8fe4b88ee7a4bee4bc9ae8a784e88c83efbc8ce58a9fe883bde698afe8aea9e5b7aee5bc82e69c89e5ba8fe8808ce99d9ee68ab9e5b9b3e5b7aee5bc82efbc9be3808ce5858be5b7b1e5a48de7a4bce4b8bae4bb81e3808defbc88e3808ae9a29ce6b88ae3808befbc89efbc9b0a2d20e5909be5ad90e596bbe4ba8ee4b989efbc8ce5b08fe4babae596bbe4ba8ee588a9efbc88e3808ae9878ce4bb81e3808befbc89efbc9be5909be5ad90e5928ce8808ce4b88de5908cefbc8ce5b08fe4babae5908ce8808ce4b88de5928cefbc88e3808ae5ad90e8b7afe3808befbc89efbc9b0a2d20e5ada6e8808ce4b88de6809de58899e7bd94efbc8ce6809de8808ce4b88de5ada6e58899e6ae86efbc88e3808ae4b8bae694bfe3808befbc89efbc9be79fa5e4b98be4b8bae79fa5e4b98befbc8ce4b88de79fa5e4b8bae4b88de79fa5efbc8ce698afe79fa5e4b99fefbc88e3808ae4b8bae694bfe3808befbc89e380820a0ae58492e5aeb6e4bfaee8baabe5ba8fe58897efbc9ae6a0bce789a9e28692e887b4e79fa5e28692e8af9ae6848fe28692e6ada3e5bf83e28692e4bfaee8baabefbc88e3808ae5a4a7e5ada6e3808befbc89efbc8ce9bd90e5aeb6e6b2bbe59bbde5b9b3e5a4a9e4b88be28094e28094e4b8aae4babae4bfaee585bbe4b88ee585ace585b1e7a7a9e5ba8fe8bf9ee7bbade8b4afe9809ae380820a0ae5ba94e794a8efbc9ae4babae99985e586b2e7aa81e4b8ade58588e997aee3808ce5b7b1e68980e4b88de6acb2e3808de698afe590a6e6ada3e58aa0e8afb8e5afb9e696b9efbc9be8af84e4bbb7e4bb96e4babae58588e79c8be585b6e8a18cefbc88e7a4bcefbc89e5868de79c8be585b6e5bf83efbc88e4bb81efbc89efbc8ce981bfe5858de4bba5e58aa8e69cbae681b6e6848fe8a7a3e9878ae5a4b1e7a4bce380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae98193e5beb7e99c80e8a681e58685e5a496e58f8ce8bda8e28094e28094e58685e59ca8e585b1e68385efbc88e4bb81efbc8ce68ea8e5b7b1e58f8ae4babae79a84e68385e6849fe689a9e5b195efbc89e68f90e4be9be58aa8e58a9befbc8ce5a496e59ca8e8a784e88c83efbc88e7a4bcefbc89e68f90e4be9be58fafe6938de4bd9ce79a84e8a18ce4b8bae8beb9e7958cefbc8ce998b2e6ada2e59684e6848fe58f98e68890e58692e78aafe38082e3808ce5928ce8808ce4b88de5908ce3808de698afe7bea4e4bd93e5a49ae6a0b7e680a7e4b88be79a84e585b1e5ad98e7ae97e6b395efbc9ae4bf9de68c81e5b7aee5bc82e4bd86e7bbb4e68c81e58d8fe4bd9cefbc8ce6af94e5bcbae588b6e4b880e887b4e69bb4e7a8b3e5ae9ae380820a', 'hex'),
    1412, 494,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_confucius'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'c6a1d194-d670-5f0f-9ea9-dc22d681a165', '69ccd248-0867-5ca6-9418-7e982664bd89', 'b4294f37-d0a2-56aa-ac9a-2ed915b48741', 'psych_philosophy', 0, '哲学·孔子：仁、礼与恕道',
    NULL, NULL, 0, 384,
    '# 孔子：仁、礼与恕道

孔子（前551–前479）以「仁」为内在核心、以「礼」为外在规范：
- 仁＝爱人（《论语·颜渊》「樊迟问仁。子曰：爱人」），实践路径是「忠恕」：忠＝尽己，恕＝「己所不欲，勿施于人」（《论语·卫灵公》；另见《公冶长》「我不欲人之加诸我也，吾亦欲无加诸人」）；
- 礼＝周代礼乐仪式与社会规范，功能是让差异有序而非抹平差异；「克己复礼为仁」（《颜渊》）；
- 君子喻于义，小人喻于利（《里仁》）；君子和而不同，小人同而不和（《子路》）；
- 学而不思则罔，思而不学则殆（《为政》）；知之为知之，不知为不知，是知也（《为政》）。

儒家修身序列：格物→致知→诚意→正心→修身（《大学》），齐家治国平天下——个人修养与公共秩序连续贯通。

应用：人际冲突中先问「己所不欲」是否正加诸对方；评价他人先看其行（礼）再看其心（仁），避免以动机恶意解释失礼。', '# 孔子：仁、礼与恕道

孔子（前551–前479）以「仁」为内在核心、以「礼」为外在规范：
- 仁＝爱人（《论语·颜渊》「樊迟问仁。子曰：爱人」），实践路径是「忠恕」：忠＝尽己，恕＝「己所不欲，勿施于人」（《论语·卫灵公》；另见《公冶长》「我不欲人之加诸我也，吾亦欲无加诸人」）；
- 礼＝周代礼乐仪式与社会规范，功能是让差异有序而非抹平差异；「克己复礼为仁」（《颜渊》）；
- 君子喻于义，小人喻于利（《里仁》）；君子和而不同，小人同而不和（《子路》）；
- 学而不思则罔，思而不学则殆（《为政》）；知之为知之，不知为不知，是知也（《为政》）。

儒家修身序列：格物→致知→诚意→正心→修身（《大学》），齐家治国平天下——个人修养与公共秩序连续贯通。

应用：人际冲突中先问「己所不欲」是否正加诸对方；评价他人先看其行（礼）再看其心（仁），避免以动机恶意解释失礼。
孔子 儒家 仁 礼 恕 己所不欲勿施于人 克己复礼 论语 Confucius', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_confucius',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '孔子', '儒家', '仁', '礼', '恕', '己所不欲勿施于人', '克己复礼', '论语']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '81e95d00-6246-5782-abf7-6873a2d5be8b', '69ccd248-0867-5ca6-9418-7e982664bd89', 'b4294f37-d0a2-56aa-ac9a-2ed915b48741', 'psych_philosophy', 1, '原理',
    NULL, NULL, 386, 494,
    '## 原理

原理：道德需要内外双轨——内在共情（仁，推己及人的情感扩展）提供动力，外在规范（礼）提供可操作的行为边界，防止善意变成冒犯。「和而不同」是群体多样性下的共存算法：保持差异但维持协作，比强制一致更稳定。', '## 原理

原理：道德需要内外双轨——内在共情（仁，推己及人的情感扩展）提供动力，外在规范（礼）提供可操作的行为边界，防止善意变成冒犯。「和而不同」是群体多样性下的共存算法：保持差异但维持协作，比强制一致更稳定。
孔子 儒家 仁 礼 恕 己所不欲勿施于人 克己复礼 论语 Confucius', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_confucius',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '孔子', '儒家', '仁', '礼', '恕', '己所不欲勿施于人', '克己复礼', '论语']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 道家：道法自然、无为与反者道之动
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '4a8b4620-1c71-5d95-a1b6-488dd59c1fa9', 'psych_philosophy', 'REFERENCE', '道家：道法自然、无为与反者道之动', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    '81494e87b0e7c0f465506a9494a30db2afd8fdc68eabddde14b8349d3c5a7f58', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_daoism',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["老子", "庄子", "道家", "无为", "道", "反者道之动", "柔弱胜刚强", "齐物", "Laozi", "Zhuangzi", "Taoism"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_daoism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'e39aa2df-2cfa-58f5-9fea-39001729c18d', '4a8b4620-1c71-5d95-a1b6-488dd59c1fa9', 'psych_philosophy', '道家：道法自然、无为与反者道之动', 'psych_philosophy/phil_daoism.md',
    'text/markdown', '.md', '81494e87b0e7c0f465506a9494a30db2afd8fdc68eabddde14b8349d3c5a7f58', decode('2320e98193e5aeb6efbc9ae98193e6b395e887aae784b6e38081e697a0e4b8bae4b88ee58f8de88085e98193e4b98be58aa80a0ae98193e5aeb6e4bba5e3808ce98193e3808de4b8bae4b887e789a9e69cace6ba90e4b88ee8bf90e8a18ce8a784e5be8befbc9ae3808ce69c89e789a9e6b7b7e68890efbc8ce58588e5a4a9e59cb0e7949fe280a6e280a6e5bcbae5ad97e4b98be69bb0e98193e3808defbc88e3808ae88081e5ad90e3808b3235e7aba0efbc89efbc9be3808ce4babae6b395e59cb0efbc8ce59cb0e6b395e5a4a9efbc8ce5a4a9e6b395e98193efbc8ce98193e6b395e887aae784b6e3808defbc883235e7aba0efbc89e380820ae6a0b8e5bf83e591bde9a298efbc9a0a2d20e697a0e4b8bae8808ce697a0e4b88de4b8baefbc9ae4b88de698afe4b88de5819ae4ba8befbc8ce8808ce698afe4b88de5a684e4b8bae38081e4b88de4bba5e4b8bbe8a782e6848fe5bf97e5bcbae68ea8efbc88e3808ce4b8bae5ada6e697a5e79b8aefbc8ce4b8bae98193e697a5e68d9fe3808d3438e7aba0efbc89efbc9b0a2d20e58f8de88085e98193e4b98be58aa8efbc9ae4ba8be789a9e59091e79bb8e58f8de696b9e59091e8bdace58c96efbc883737e7aba0e3808ce68896e68a91e4b98be8808ce79b8ae9ab98efbc8ce68896e5ba9fe4b98be8808ce9aaa4e585b4e3808de4b98be6848fefbc9b3430e7aba0efbc89efbc9be69f94e5bcb1e8839ce5889ae5bcbae28094e28094e3808ce5a4a9e4b88be4b98be887b3e69f94efbc8ce9a9b0e9aa8be5a4a9e4b88be4b98be887b3e59d9ae3808defbc883433e7aba0efbc89efbc8ce6b0b4e694bbe59d9ae5bcbaefbc9b0a2d20e7a5b8e7a68fe79bb8e5809aefbc9ae3808ce7a5b8e585aee7a68fe4b98be68980e5809aefbc8ce7a68fe585aee7a5b8e4b98be68980e4bc8fe3808defbc883538e7aba0efbc89efbc9b0a2d20e5ba84e5ad90efbc9ae9bd90e789a9e28094e28094e698afe99d9ee5afb9e99499e4be9de8a786e8a792e8808ce5ae9aefbc88e3808ce5bdbce4baa6e4b880e698afe99d9eefbc8ce6ada4e4baa6e4b880e698afe99d9ee3808be3808ae9bd90e789a9e8aebae3808befbc89efbc9be5ba96e4b881e8a7a3e7899be28094e28094e4be9de585b6e5a4a9e79086efbc88e8a784e5be8befbc89e8808ce99d9ee89baee58a9befbc8ce3808ce4bba5e7a59ee98187e8808ce4b88de4bba5e79baee8a786e3808defbc9be697a0e794a8e4b98be794a8efbc88e3808ae4babae997b4e4b896e3808befbc89e380820a0ae5ba94e794a8efbc9ae9a1b9e79baee5bcbae68ea8e4b88de58aa8e697b6e69a82e7bc93e8a782e5af9fefbc88e9a1bae58abfefbc89efbc9be5a484e4ba8ee5bcb1e58abfe697b6e4bf9de5ad98e5ae9ee58a9be5be85e697b6efbc88e58f8de88085e98193e4b98be58aa8efbc89efbc9be8a2abe8af84e4bbb7e3808ce4b88de8a18ce3808de697b6e6a380e69fa5e698afe590a6e8a786e8a792e58d95e4b880efbc88e9bd90e789a9efbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae7b3bbe7bb9fe585b7e69c89e887aae68891e7bb84e7bb87e4b88ee591a8e69c9fe6b3a2e58aa8e680a7efbc88e789a9e69e81e5bf85e58f8defbc89efbc8ce4babae4b8bae5bcbae58aa0e79a84e7a7a9e5ba8fe6b688e88097e883bde9878fe4b894e69893e68a98efbc8ce9a1bae5ba94e7b3bbe7bb9fe58685e59ca8e8a784e5be8befbc88e98193efbc89e79a84e5b9b2e9a284e68890e69cace69c80e4bd8ee28094e28094e8bf99e698afe3808ce697a0e4b8bae3808de79a84e68ea7e588b6e7b3bbe7bb9fe8a7a3e9878aefbc9ae69c80e5b08fe5b9b2e9a284e8bebee69c80e5a4a7e7a8b3e68081efbc9be8aea4e79fa5e4b88aefbc8ce3808ce9bd90e789a9e3808de58db3e8a786e8a792e7bdaee68da2efbc8ce5878fe5b091e78bace696ade8aebae586b2e7aa81e380820a', 'hex'),
    1439, 507,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_daoism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'a5390f48-8422-5359-ad7c-335ac7768009', 'e39aa2df-2cfa-58f5-9fea-39001729c18d', '4a8b4620-1c71-5d95-a1b6-488dd59c1fa9', 'psych_philosophy', 0, '哲学·道家：道法自然、无为与反者道之动',
    NULL, NULL, 0, 392,
    '# 道家：道法自然、无为与反者道之动

道家以「道」为万物本源与运行规律：「有物混成，先天地生……强字之曰道」（《老子》25章）；「人法地，地法天，天法道，道法自然」（25章）。
核心命题：
- 无为而无不为：不是不做事，而是不妄为、不以主观意志强推（「为学日益，为道日损」48章）；
- 反者道之动：事物向相反方向转化（77章「或抑之而益高，或废之而骤兴」之意；40章）；柔弱胜刚强——「天下之至柔，驰骋天下之至坚」（43章），水攻坚强；
- 祸福相倚：「祸兮福之所倚，福兮祸之所伏」（58章）；
- 庄子：齐物——是非对错依视角而定（「彼亦一是非，此亦一是非》《齐物论》）；庖丁解牛——依其天理（规律）而非蛮力，「以神遇而不以目视」；无用之用（《人间世》）。

应用：项目强推不动时暂缓观察（顺势）；处于弱势时保存实力待时（反者道之动）；被评价「不行」时检查是否视角单一（齐物）。', '# 道家：道法自然、无为与反者道之动

道家以「道」为万物本源与运行规律：「有物混成，先天地生……强字之曰道」（《老子》25章）；「人法地，地法天，天法道，道法自然」（25章）。
核心命题：
- 无为而无不为：不是不做事，而是不妄为、不以主观意志强推（「为学日益，为道日损」48章）；
- 反者道之动：事物向相反方向转化（77章「或抑之而益高，或废之而骤兴」之意；40章）；柔弱胜刚强——「天下之至柔，驰骋天下之至坚」（43章），水攻坚强；
- 祸福相倚：「祸兮福之所倚，福兮祸之所伏」（58章）；
- 庄子：齐物——是非对错依视角而定（「彼亦一是非，此亦一是非》《齐物论》）；庖丁解牛——依其天理（规律）而非蛮力，「以神遇而不以目视」；无用之用（《人间世》）。

应用：项目强推不动时暂缓观察（顺势）；处于弱势时保存实力待时（反者道之动）；被评价「不行」时检查是否视角单一（齐物）。
老子 庄子 道家 无为 道 反者道之动 柔弱胜刚强 齐物 Laozi Zhuangzi Taoism', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_daoism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '老子', '庄子', '道家', '无为', '道', '反者道之动', '柔弱胜刚强', '齐物']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '29a6c388-0646-56da-86ce-0115bb05f39c', 'e39aa2df-2cfa-58f5-9fea-39001729c18d', '4a8b4620-1c71-5d95-a1b6-488dd59c1fa9', 'psych_philosophy', 1, '原理',
    NULL, NULL, 394, 507,
    '## 原理

原理：系统具有自我组织与周期波动性（物极必反），人为强加的秩序消耗能量且易折，顺应系统内在规律（道）的干预成本最低——这是「无为」的控制系统解释：最小干预达最大稳态；认知上，「齐物」即视角置换，减少独断论冲突。', '## 原理

原理：系统具有自我组织与周期波动性（物极必反），人为强加的秩序消耗能量且易折，顺应系统内在规律（道）的干预成本最低——这是「无为」的控制系统解释：最小干预达最大稳态；认知上，「齐物」即视角置换，减少独断论冲突。
老子 庄子 道家 无为 道 反者道之动 柔弱胜刚强 齐物 Laozi Zhuangzi Taoism', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_daoism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '老子', '庄子', '道家', '无为', '道', '反者道之动', '柔弱胜刚强', '齐物']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 存在主义：存在先于本质、自由与责任
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '6e550b23-edcc-57ce-a129-83cd525a6ebc', 'psych_philosophy', 'REFERENCE', '存在主义：存在先于本质、自由与责任', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    'c6a77caa9f1102c212d4ec01558fb88f5c4e12c70d0d8decd97bf4a1cddf016d', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_existentialism',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["存在主义", "萨特", "海德格尔", "加缪", "克尔凯郭尔", "存在先于本质", "自欺", "西西弗神话", "意义", "Sartre", "Camus"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_existentialism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '6664d7c6-64e6-5510-9f3c-936084337821', '6e550b23-edcc-57ce-a129-83cd525a6ebc', 'psych_philosophy', '存在主义：存在先于本质、自由与责任', 'psych_philosophy/phil_existentialism.md',
    'text/markdown', '.md', 'c6a77caa9f1102c212d4ec01558fb88f5c4e12c70d0d8decd97bf4a1cddf016d', decode('2320e5ad98e59ca8e4b8bbe4b989efbc9ae5ad98e59ca8e58588e4ba8ee69cace8b4a8e38081e887aae794b1e4b88ee8b4a3e4bbbb0a0ae5ad98e59ca8e4b8bbe4b989e6a0b8e5bf83e591bde9a298e3808ce5ad98e59ca8e58588e4ba8ee69cace8b4a8e3808defbc88e890a8e789b9efbc89efbc9ae4babae58588e5ad98e59ca8efbc8ce9809ae8bf87e98089e68ba9e4b88ee8a18ce58aa8e5ae9ae4b989e887aae5b7b1e698afe4bb80e4b988efbc9be6b2a1e69c89e9a284e8aebee79a84e4babae680a7e59bbee7bab8efbc88e5afb9e6af94efbc9ae7bab8e58880e58588e69c89e794a8e98094e5868de8a2abe588b6e980a0efbc89e380820ae585b3e994aee6a682e5bfb5efbc9a0a2d20e887aae794b1e4b88ee8b4a3e4bbbbefbc9ae3808ce4babae8a2abe588a4e5a484e887aae794b1e3808defbc88e890a8e789b9efbc89e28094e28094e887aae794b1e4b88de698afe8bdbbe69dbee8808ce698afe8b49fe68b85efbc8ce98083e981bfe887aae794b1e8bf9be585a5e3808ce887aae6acbae3808defbc886d6175766169736520666f69efbc8ce5a682e3808ce68891e6b2a1e58a9ee6b395e3808de3808ce68891e58faae698afe8818ce4bd8de59ca8e689a7e8a18ce3808defbc89efbc9b0a2d20e6b5b7e5beb7e6a0bce5b094efbc9ae59091e6adbbe8808ce7949fe28094e28094e6848fe8af86e588b0e69c89e99990e680a7e6898de69cace79c9fe59cb0e7949fe6b4bbefbc9be3808ce5b8b8e4babae3808defbc88646173204d616eefbc89e8aea9e4babae6b289e6b2a6e4ba8ee99a8fe5a4a7e6b581efbc9b0a2d20e5858be5b094e587afe983ade5b094efbc9ae784a6e89991e698afe3808ce887aae794b1e79a84e79ca9e69995e3808defbc8ce4babae99c80e7bb8fe8bf87e5aea1e7be8ee28692e4bca6e79086e28692e5ae97e69599e4b889e998b6e6aeb5e5819ae587bae99d9ee79086e680a7e79a84e3808c206c656170efbc88e8b783e8bf81efbc89e3808de68890e4b8bae887aae5b7b1efbc9b0a2d20e58aa0e7bcaaefbc9ae88d92e8af9eefbc9de4babae5afb9e6848fe4b989e79a84e6b8b4e69c9bc397e4b896e7958ce6b289e9bb98efbc9be59b9ee5ba94e4b88de698afe887aae69d80e4b99fe4b88de698afe4bfa1e4bbb0e4b98be8b783efbc8ce8808ce698afe58f8de68a97e28094e28094e3808ce5bf85e9a1bbe683b3e8b1a1e8a5bfe8a5bfe5bc97e698afe5b9b8e7a68fe79a84e3808defbc88e68ea8e79fb3e4b88ae5b1b1e69cace8baabe8b6b3e4bba5e58585e5ae9ee4babae5bf83efbc89efbc9b0a2d20e5bc97e585b0e5858be5b094efbc88e6848fe4b989e79697e6b395efbc89efbc9ae4babae68980e68ba5e69c89e79a84e4bbbbe4bd95e4b89ce8a5bfe983bde58fafe4bba5e8a2abe589a5e5a4baefbc8ce594afe78bace3808ce59ca8e4bbbbe4bd95e7bb99e5ae9ae78eafe5a283e4b88be98089e68ba9e887aae5b7b1e68081e5baa6e3808de79a84e887aae794b1e4b88de883bde8a2abe589a5e5a4baefbc9be6848fe4b989e9809ae8bf87e5889be980a0e38081e4bd93e9aa8cefbc88e788b1efbc89e38081e88ba6e99abee4b8ade79a84e68081e5baa6e4b889e69da1e98094e5be84e58f91e78eb0e380820a0ae5ba94e794a8efbc9ae3808ce68891e4b88de5be97e4b88de3808de58fa5e5bc8fe587bae78eb0e697b6e6a380e69fa5e698afe590a6e887aae6acbaefbc9be59bb0e5a283e4b8ade58cbae58886e3808ce4b88de883bde694b9e58f98e79a84e4ba8be3808de4b88ee3808ce4bb8de883bde98089e68ba9e79a84e68081e5baa6e3808de380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae6848fe4b989e4b88de698afe8a2abe58f91e78eb0e79a84e5afb9e8b1a1e8808ce698afe8a2abe69e84e5bbbae79a84e585b3e7b3bbe28094e28094e8a18ce58aa8e8b58be4ba88e98089e68ba9e4bba5e9878de9878fefbc9be784a6e89991e6ba90e4ba8ee58fafe883bde680a7efbc88e887aae794b1efbc89e8808ce99d9ee5a881e88381efbc8ce59ba0e6ada4e784a6e89991e6ada3e5b8b8e58c96e5908ee58fafe8bdace58c96e4b8bae58aa8e58a9befbc9be69cace79c9fe680a7efbc8861757468656e746963697479efbc89efbc9de4b8bae887aae5b7b1e79a84e98089e68ba9e8b49fe8b4a3e5b9b6e68c81e7bbade9878de58699e887aae68891e58f99e4ba8be380820a', 'hex'),
    1625, 586,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_existentialism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '058dffe6-95a2-50e4-9562-8ca47e070c64', '6664d7c6-64e6-5510-9f3c-936084337821', '6e550b23-edcc-57ce-a129-83cd525a6ebc', 'psych_philosophy', 0, '哲学·存在主义：存在先于本质、自由与责任',
    NULL, NULL, 0, 476,
    '# 存在主义：存在先于本质、自由与责任

存在主义核心命题「存在先于本质」（萨特）：人先存在，通过选择与行动定义自己是什么；没有预设的人性图纸（对比：纸刀先有用途再被制造）。
关键概念：
- 自由与责任：「人被判处自由」（萨特）——自由不是轻松而是负担，逃避自由进入「自欺」（mauvaise foi，如「我没办法」「我只是职位在执行」）；
- 海德格尔：向死而生——意识到有限性才本真地生活；「常人」（das Man）让人沉沦于随大流；
- 克尔凯郭尔：焦虑是「自由的眩晕」，人需经过审美→伦理→宗教三阶段做出非理性的「 leap（跃迁）」成为自己；
- 加缪：荒诞＝人对意义的渴望×世界沉默；回应不是自杀也不是信仰之跃，而是反抗——「必须想象西西弗是幸福的」（推石上山本身足以充实人心）；
- 弗兰克尔（意义疗法）：人所拥有的任何东西都可以被剥夺，唯独「在任何给定环境下选择自己态度」的自由不能被剥夺；意义通过创造、体验（爱）、苦难中的态度三条途径发现。

应用：「我不得不」句式出现时检查是否自欺；困境中区分「不能改变的事」与「仍能选择的态度」。', '# 存在主义：存在先于本质、自由与责任

存在主义核心命题「存在先于本质」（萨特）：人先存在，通过选择与行动定义自己是什么；没有预设的人性图纸（对比：纸刀先有用途再被制造）。
关键概念：
- 自由与责任：「人被判处自由」（萨特）——自由不是轻松而是负担，逃避自由进入「自欺」（mauvaise foi，如「我没办法」「我只是职位在执行」）；
- 海德格尔：向死而生——意识到有限性才本真地生活；「常人」（das Man）让人沉沦于随大流；
- 克尔凯郭尔：焦虑是「自由的眩晕」，人需经过审美→伦理→宗教三阶段做出非理性的「 leap（跃迁）」成为自己；
- 加缪：荒诞＝人对意义的渴望×世界沉默；回应不是自杀也不是信仰之跃，而是反抗——「必须想象西西弗是幸福的」（推石上山本身足以充实人心）；
- 弗兰克尔（意义疗法）：人所拥有的任何东西都可以被剥夺，唯独「在任何给定环境下选择自己态度」的自由不能被剥夺；意义通过创造、体验（爱）、苦难中的态度三条途径发现。

应用：「我不得不」句式出现时检查是否自欺；困境中区分「不能改变的事」与「仍能选择的态度」。
存在主义 萨特 海德格尔 加缪 克尔凯郭尔 存在先于本质 自欺 西西弗神话 意义 Sartre Camus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_existentialism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '存在主义', '萨特', '海德格尔', '加缪', '克尔凯郭尔', '存在先于本质', '自欺', '西西弗神话']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'd59fc01e-93c0-5816-b94a-05c8f39a6479', '6664d7c6-64e6-5510-9f3c-936084337821', '6e550b23-edcc-57ce-a129-83cd525a6ebc', 'psych_philosophy', 1, '原理',
    NULL, NULL, 478, 586,
    '## 原理

原理：意义不是被发现的对象而是被构建的关系——行动赋予选择以重量；焦虑源于可能性（自由）而非威胁，因此焦虑正常化后可转化为动力；本真性（authenticity）＝为自己的选择负责并持续重写自我叙事。', '## 原理

原理：意义不是被发现的对象而是被构建的关系——行动赋予选择以重量；焦虑源于可能性（自由）而非威胁，因此焦虑正常化后可转化为动力；本真性（authenticity）＝为自己的选择负责并持续重写自我叙事。
存在主义 萨特 海德格尔 加缪 克尔凯郭尔 存在先于本质 自欺 西西弗神话 意义 Sartre Camus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_existentialism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '存在主义', '萨特', '海德格尔', '加缪', '克尔凯郭尔', '存在先于本质', '自欺', '西西弗神话']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 斯多葛：控制二分法与情绪即判断
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '4a3cc309-a08b-57d4-b216-4795f465cd2c', 'psych_philosophy', 'REFERENCE', '斯多葛：控制二分法与情绪即判断', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    'a5288a7f2672a67fb76501ea21945982ab8cef7d10c18a9d0a387c6bc4340ed3', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_stoicism',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["斯多葛", "爱比克泰德", "塞内加", "马可奥勒留", "控制二分法", " dichotomy of control", "Stoicism", "情绪即判断"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_stoicism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '9486beb9-2da3-5f13-9e82-32a069a7b085', '4a3cc309-a08b-57d4-b216-4795f465cd2c', 'psych_philosophy', '斯多葛：控制二分法与情绪即判断', 'psych_philosophy/phil_stoicism.md',
    'text/markdown', '.md', 'a5288a7f2672a67fb76501ea21945982ab8cef7d10c18a9d0a387c6bc4340ed3', decode('2320e696afe5a49ae8919befbc9ae68ea7e588b6e4ba8ce58886e6b395e4b88ee68385e7bbaae58db3e588a4e696ad0a0ae696afe5a49ae8919be5ada6e6b4beefbc88e88a9de8afbae28692e5858be5be8be8a5bfe6b3a2e696afe28692e788b1e6af94e5858be6b3b0e5beb7e28692e5a19ee58685e58aa0e28692e9a9ace58fafc2b7e5a5a5e58b92e79599efbc89e5ae9ee8b7b5e7bab2e9a286efbc9a0a2d20e68ea7e588b6e4ba8ce58886e6b395efbc88e788b1e6af94e5858be6b3b0e5beb7e3808ae6898be5868ce3808be7acace4b880e69da1efbc89efbc9ae69c89e4ba9be4ba8be58f96e586b3e4ba8ee68891e4bbacefbc88e588a4e696ade38081e6848fe59bbee38081e8a18ce58aa8efbc89efbc8ce69c89e4ba9be4b88de58f96e586b3e4ba8ee68891e4bbacefbc88e8baabe4bd93e38081e4bb96e4babae8af84e4bbb7e38081e7bb93e69e9ce38081e587bae8baabefbc89efbc9be7979be88ba6e6ba90e4ba8ee68a8ae5b9b8e7a68fe5af84e68998e4ba8ee5908ee88085efbc9b0a2d20e68385e7bbaae58db3e588a4e696adefbc9ae68385e7bbaae4b88de698afe4ba8be4bbb6e69cace8baabe8808ce698afe5afb9e4ba8be4bbb6e79a84e588a4e696adefbc88e3808ce689b0e58aa8e68891e4bbace79a84e4b88de698afe4ba8be68385e69cace8baabefbc8ce8808ce698afe68891e4bbace5afb9e4ba8be68385e79a84e79c8be6b395e3808de28094e28094e3808ae6898be5868ce3808b35efbc9be59f83e79aaee5858be6b3b0e789b9efbc89efbc9be694b9e58f98e588a4e696ade58db3e58fafe694b9e58f98e68385e7bbaaefbc88e58db0e8b1a1e2869220617373656e7420e5908ce6848fe4b98be997b4e69c89e697b6e997b4e99a99efbc89efbc9b0a2d20e5969ce6aca2e4b88ee58e8ce681b6e4b98be5a496e79a86e698af20696e646966666572656e74efbc88e697a0e585b3e7b4a7e8a681e9a1b9efbc89efbc9ae581a5e5bab7e38081e8b4a2e5af8ce38081e5908de5a3b0e5b19ee3808c2070726566657272656420696e646966666572656e74efbc88e59088e5ae9ce79a84e697a0e585b3e9a1b9efbc89e3808de28094e28094e58fafe4bba5e8bfbde6b182e4bd86e4b88de4be9de8b596efbc9b0a2d20e9a9ace58fafc2b7e5a5a5e58b92e79599e3808ae6b289e6809de5bd95e3808befbc9ae3808ce4bda0e5afb9e4ba8be789a9e79a84e79c8be6b39520796f7572206f70696e696f6e20e698afe4bda0e79a84e8b4a2e4baa7efbc8ce692a4e99480e5ae83efbc8ce4bda0e9878de88eb7e5b9b3e99d99e3808defbc9be5a19ee58685e58aa0e3808ae8aebae5ae89e685b0e3808befbc9ae9a284e683b3e69c80e59d8fefbc887072656d656469746174696f206d616c6f72756defbc89e4bba5e9998de4bd8ee586b2e587bbe380820a0ae5ba94e794a8efbc9ae784a6e89991e697b6e58897e8a1a8e58cbae58886e3808ce68891e883bde68ea7e588b6e79a842fe68891e4b88de883bde68ea7e588b6e79a84e3808defbc8ce58faae5afb9e5898de88085e588b6e5ae9ae8a18ce58aa8efbc9be8a2abe58692e78aafe697b6e58588e6a380e69fa5e3808ce8bf99e698afe4bb96e79a84e588a4e696ade5bcbae58aa0e7bb99e68891e79a84e58db0e8b1a1efbc8ce68891e698afe590a6e5bf85e9a1bbe5908ce6848fe3808de380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae8aea4e79fa5e8af84e4bbb7e4b8ade4bb8be68385e7bbaaefbc88e78eb0e4bba3434254e79a84e79bb4e68ea5e58588e9a9b1e28094e28094e59f83e588a9e696af52454254e4b88ee8b49de5858be8aea4e79fa5e79697e6b395e59d87e5bc95e788b1e6af94e5858be6b3b0e5beb7efbc89efbc9be68a8ae8af84e4bbb7e782b9e4bb8ee4b88de58fafe68ea7e7bb93e69e9ce7a7bbe59b9ee58fafe68ea7e588a4e696adefbc8ce68385e7bbaae6b3a2e58aa8e6ba90e58db3e8a2abe58887e696adefbc9be9a284e6bc94e88ba6e99abee9809ae8bf87e4b9a0e683afe58c96e9998de4bd8ee9a284e69c9fe8afafe5b7aee5b8a6e69da5e79a84e7979be88ba6e380820a', 'hex'),
    1525, 583,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_stoicism'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b4285a26-7bf0-5b28-9b8b-371bacbd88f3', '9486beb9-2da3-5f13-9e82-32a069a7b085', '4a3cc309-a08b-57d4-b216-4795f465cd2c', 'psych_philosophy', 0, '哲学·斯多葛：控制二分法与情绪即判断',
    NULL, NULL, 0, 478,
    '# 斯多葛：控制二分法与情绪即判断

斯多葛学派（芝诺→克律西波斯→爱比克泰德→塞内加→马可·奥勒留）实践纲领：
- 控制二分法（爱比克泰德《手册》第一条）：有些事取决于我们（判断、意图、行动），有些不取决于我们（身体、他人评价、结果、出身）；痛苦源于把幸福寄托于后者；
- 情绪即判断：情绪不是事件本身而是对事件的判断（「扰动我们的不是事情本身，而是我们对事情的看法」——《手册》5；埃皮克泰特）；改变判断即可改变情绪（印象→ assent 同意之间有时间隙）；
- 喜欢与厌恶之外皆是 indifferent（无关紧要项）：健康、财富、名声属「 preferred indifferent（合宜的无关项）」——可以追求但不依赖；
- 马可·奥勒留《沉思录》：「你对事物的看法 your opinion 是你的财产，撤销它，你重获平静」；塞内加《论安慰》：预想最坏（premeditatio malorum）以降低冲击。

应用：焦虑时列表区分「我能控制的/我不能控制的」，只对前者制定行动；被冒犯时先检查「这是他的判断强加给我的印象，我是否必须同意」。', '# 斯多葛：控制二分法与情绪即判断

斯多葛学派（芝诺→克律西波斯→爱比克泰德→塞内加→马可·奥勒留）实践纲领：
- 控制二分法（爱比克泰德《手册》第一条）：有些事取决于我们（判断、意图、行动），有些不取决于我们（身体、他人评价、结果、出身）；痛苦源于把幸福寄托于后者；
- 情绪即判断：情绪不是事件本身而是对事件的判断（「扰动我们的不是事情本身，而是我们对事情的看法」——《手册》5；埃皮克泰特）；改变判断即可改变情绪（印象→ assent 同意之间有时间隙）；
- 喜欢与厌恶之外皆是 indifferent（无关紧要项）：健康、财富、名声属「 preferred indifferent（合宜的无关项）」——可以追求但不依赖；
- 马可·奥勒留《沉思录》：「你对事物的看法 your opinion 是你的财产，撤销它，你重获平静」；塞内加《论安慰》：预想最坏（premeditatio malorum）以降低冲击。

应用：焦虑时列表区分「我能控制的/我不能控制的」，只对前者制定行动；被冒犯时先检查「这是他的判断强加给我的印象，我是否必须同意」。
斯多葛 爱比克泰德 塞内加 马可奥勒留 控制二分法  dichotomy of control Stoicism 情绪即判断', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_stoicism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '斯多葛', '爱比克泰德', '塞内加', '马可奥勒留', '控制二分法', ' dichotomy of control', 'Stoicism', '情绪即判断']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'e8c91ae1-2942-5bab-99b7-df6750e71a6f', '9486beb9-2da3-5f13-9e82-32a069a7b085', '4a3cc309-a08b-57d4-b216-4795f465cd2c', 'psych_philosophy', 1, '原理',
    NULL, NULL, 480, 583,
    '## 原理

原理：认知评价中介情绪（现代CBT的直接先驱——埃利斯REBT与贝克认知疗法均引爱比克泰德）；把评价点从不可控结果移回可控判断，情绪波动源即被切断；预演苦难通过习惯化降低预期误差带来的痛苦。', '## 原理

原理：认知评价中介情绪（现代CBT的直接先驱——埃利斯REBT与贝克认知疗法均引爱比克泰德）；把评价点从不可控结果移回可控判断，情绪波动源即被切断；预演苦难通过习惯化降低预期误差带来的痛苦。
斯多葛 爱比克泰德 塞内加 马可奥勒留 控制二分法  dichotomy of control Stoicism 情绪即判断', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_stoicism',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '斯多葛', '爱比克泰德', '塞内加', '马可奥勒留', '控制二分法', ' dichotomy of control', 'Stoicism', '情绪即判断']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 逻辑基础：有效性与常见谬误
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'bdef7622-8889-5c97-9da2-87ed4b6a19df', 'psych_philosophy', 'REFERENCE', '逻辑基础：有效性与常见谬误', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    '753ea63ca66c548a1a09fba1a5596750586f066edf036f85aa47347125ab55bc', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_logic',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["逻辑", "三段论", "充分条件", "必要条件", "谬误", "人身攻击", "稻草人", "滑坡谬误", "假二难", "以偏概全", "logic", "syllogism"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_logic'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '03ac830e-4320-55b0-bf9c-5f21b54c34fa', 'bdef7622-8889-5c97-9da2-87ed4b6a19df', 'psych_philosophy', '逻辑基础：有效性与常见谬误', 'psych_philosophy/phil_logic.md',
    'text/markdown', '.md', '753ea63ca66c548a1a09fba1a5596750586f066edf036f85aa47347125ab55bc', decode('2320e980bbe8be91e59fbae7a180efbc9ae69c89e69588e680a7e4b88ee5b8b8e8a781e8b0ace8afaf0a0ae8aebae8af81efbc9de5898de68f902be7bb93e8aebaefbc9be8af84e4bcb0e4b8a4e997aeefbc9ae5898de68f90e79c9fe4b88de79c9fefbc9fe68ea8e79086e69c89e69588e59097efbc9f0ae69c89e69588e5bc8fefbc9a0a2d20e882afe5ae9ae5898de4bbb6efbc886d6f64757320706f6e656e73efbc89efbc9ae88ba550e5889951efbc9b50efbc9be68980e4bba551e380820a2d20e590a6e5ae9ae5908ee4bbb6efbc886d6f64757320746f6c6c656e73efbc89efbc9ae88ba550e5889951efbc9be99d9e51efbc9be68980e4bba5e99d9e50e380820a2d20e697a0e69588e5bc8fefbc88e99c80e8ada6e68395efbc89efbc9ae882afe5ae9ae5908ee4bbb6efbc88e88ba550e5889951efbc9b51efbc9be68980e4bba550e28094e28094e99499efbc8c51e58fafe883bde58fa6e69c89e58e9fe59ba0efbc89efbc9be590a6e5ae9ae5898de4bbb6efbc88e88ba550e5889951efbc9be99d9e50efbc9be68980e4bba5e99d9e51e28094e28094e99499efbc89e380820a2d20e4b889e6aeb5e8aebaefbc9ae68980e69c89e4babae983bde4bc9ae6adbbefbc9be88b8fe6a0bce68b89e5ba95e698afe4babaefbc9be68980e4bba5e88b8fe6a0bce68b89e5ba95e4bc9ae6adbbe38082e6b3a8e6848fe4b8ade9a1b9e887b3e5b091e591a8e5bbb6e4b880e6aca1efbc8ce590a6e58899e3808ce59b9be6a682e5bfb5e3808de99499e8afafe380820ae5b8b8e8a781e8b0ace8afafefbc9a0a2d20e4babae8baabe694bbe587bbefbc88e4b88de58f8de9a9b3e8aebae782b9e8808ce694bbe587bbe68f90e587bae88085efbc89efbc9be7a8bbe88d89e4babaefbc88e6adaae69bb2e5afb9e696b9e8aebae782b9e5868de694bbe587bbefbc89efbc9be6bb91e59da1efbc88e697a0e8af81e68daee79a84e8bf9ee99481e681b6e58c96efbc89efbc9be58187e4ba8ce99abeefbc88e58faae69c89e4b8a4e4b8aae98089e9a1b9efbc8ce5ae9ee99985e69bb4e5a49aefbc89efbc9be4bba5e5818fe6a682e585a8efbc88e5b08fe6a0b7e69cace68ea8e680bbe4bd93efbc89efbc9be8af89e8afb8e69d83e5a8812fe8af89e8afb8e5a4a7e4bc972fe8af89e8afb8e4bca0e7bb9fefbc9be5beaae78eafe8aebae8af81efbc88e7bb93e8aebae8978fe59ca8e5898de68f90e9878cefbc89efbc9be59088e688902fe58886e589b2e8b0ace8afafefbc88e983a8e58886e680a7e8b4a8e68ea8e695b4e4bd93e680a7e8b4a8efbc89efbc9be79bb8e585b3e289a0e59ba0e69e9cefbc88706f737420686f63efbc9ae58588e5908ee587bae78eb0e289a0e59ba0e69e9ce5afbce887b4efbc89e380820a0ae5ba94e794a8efbc9ae590ace588b0e3808ce5a4a7e5aeb6e983bde280a6e280a6e68980e4bba5e280a6e280a6e3808de6a380e69fa5e698afe590a6e8af89e8afb8e5a4a7e4bc97efbc9be590ace588b0e3808ce5a682e69e9c41e4b88de5819ae5b0b1e4bc9ae5a4a9e4b88be5a4a7e4b9b1e3808de6a380e69fa5e6bb91e59da1e993bee69da1e6af8fe6ada5e6a682e78e87efbc9be4ba89e8aebae5898de58588e794a8e4b880e58fa5e8af9de5a48de8bfb0e5afb9e696b9e8aebae782b9efbc88e998b2e7a8bbe88d89e4babaefbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae69c89e69588e680a7e58faae585b3e4b98ee5bda2e5bc8fe28094e28094e5898de68f90e79c9fe4b894e5bda2e5bc8fe69c89e69588efbc9de58fafe99da0e8aebae8af81efbc88736f756e64efbc89efbc9be6b7b7e6b786e3808ce79c9fe3808de4b88ee3808ce69c89e69588e3808de38081e6b7b7e6b786e79bb8e585b3e4b88ee59ba0e69e9cefbc8ce698afe697a5e5b8b8e68ea8e79086e4b8a4e5a4a7e7b3bbe7bb9fe680a7e6bc8fe6b49eefbc9be8b0ace8afafe4b98be68980e4bba5e69c89e69588e4bca0e692adefbc8ce698afe59ba0e4b8bae5ae83e4bbace8a7a6e58f91e68385e6849fe68db7e5be84efbc88e8baabe4bbbde8aea4e5908ce38081e68190e683a7efbc89e8808ce99d9ee8af81e68daee8af84e4bcb0e380820a', 'hex'),
    1546, 576,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_logic'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '5044325f-048c-51be-a0ad-0dc828734636', '03ac830e-4320-55b0-bf9c-5f21b54c34fa', 'bdef7622-8889-5c97-9da2-87ed4b6a19df', 'psych_philosophy', 0, '哲学·逻辑基础：有效性与常见谬误',
    NULL, NULL, 0, 463,
    '# 逻辑基础：有效性与常见谬误

论证＝前提+结论；评估两问：前提真不真？推理有效吗？
有效式：
- 肯定前件（modus ponens）：若P则Q；P；所以Q。
- 否定后件（modus tollens）：若P则Q；非Q；所以非P。
- 无效式（需警惕）：肯定后件（若P则Q；Q；所以P——错，Q可能另有原因）；否定前件（若P则Q；非P；所以非Q——错）。
- 三段论：所有人都会死；苏格拉底是人；所以苏格拉底会死。注意中项至少周延一次，否则「四概念」错误。
常见谬误：
- 人身攻击（不反驳论点而攻击提出者）；稻草人（歪曲对方论点再攻击）；滑坡（无证据的连锁恶化）；假二难（只有两个选项，实际更多）；以偏概全（小样本推总体）；诉诸权威/诉诸大众/诉诸传统；循环论证（结论藏在前提里）；合成/分割谬误（部分性质推整体性质）；相关≠因果（post hoc：先后出现≠因果导致）。

应用：听到「大家都……所以……」检查是否诉诸大众；听到「如果A不做就会天下大乱」检查滑坡链条每步概率；争论前先用一句话复述对方论点（防稻草人）。', '# 逻辑基础：有效性与常见谬误

论证＝前提+结论；评估两问：前提真不真？推理有效吗？
有效式：
- 肯定前件（modus ponens）：若P则Q；P；所以Q。
- 否定后件（modus tollens）：若P则Q；非Q；所以非P。
- 无效式（需警惕）：肯定后件（若P则Q；Q；所以P——错，Q可能另有原因）；否定前件（若P则Q；非P；所以非Q——错）。
- 三段论：所有人都会死；苏格拉底是人；所以苏格拉底会死。注意中项至少周延一次，否则「四概念」错误。
常见谬误：
- 人身攻击（不反驳论点而攻击提出者）；稻草人（歪曲对方论点再攻击）；滑坡（无证据的连锁恶化）；假二难（只有两个选项，实际更多）；以偏概全（小样本推总体）；诉诸权威/诉诸大众/诉诸传统；循环论证（结论藏在前提里）；合成/分割谬误（部分性质推整体性质）；相关≠因果（post hoc：先后出现≠因果导致）。

应用：听到「大家都……所以……」检查是否诉诸大众；听到「如果A不做就会天下大乱」检查滑坡链条每步概率；争论前先用一句话复述对方论点（防稻草人）。
逻辑 三段论 充分条件 必要条件 谬误 人身攻击 稻草人 滑坡谬误 假二难 以偏概全 logic syllogism', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_logic',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '逻辑', '三段论', '充分条件', '必要条件', '谬误', '人身攻击', '稻草人', '滑坡谬误']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '495b5a06-cb6b-56b7-b2cb-b5fda20a0880', '03ac830e-4320-55b0-bf9c-5f21b54c34fa', 'bdef7622-8889-5c97-9da2-87ed4b6a19df', 'psych_philosophy', 1, '原理',
    NULL, NULL, 465, 576,
    '## 原理

原理：有效性只关乎形式——前提真且形式有效＝可靠论证（sound）；混淆「真」与「有效」、混淆相关与因果，是日常推理两大系统性漏洞；谬误之所以有效传播，是因为它们触发情感捷径（身份认同、恐惧）而非证据评估。', '## 原理

原理：有效性只关乎形式——前提真且形式有效＝可靠论证（sound）；混淆「真」与「有效」、混淆相关与因果，是日常推理两大系统性漏洞；谬误之所以有效传播，是因为它们触发情感捷径（身份认同、恐惧）而非证据评估。
逻辑 三段论 充分条件 必要条件 谬误 人身攻击 稻草人 滑坡谬误 假二难 以偏概全 logic syllogism', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_logic',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '逻辑', '三段论', '充分条件', '必要条件', '谬误', '人身攻击', '稻草人', '滑坡谬误']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 哲学 · 思辨方法：第一性原理、思想实验与辩证追问
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '6dd4813b-6fe3-568e-88c0-ec6fd091e2b4', 'psych_philosophy', 'REFERENCE', '思辨方法：第一性原理、思想实验与辩证追问', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "philosophy", "category_label": "哲学"}'::jsonb,
    '65b241cdf328522c0bef3d9e37746f25814303ebf08a8ff070b23143634259a0', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_methods',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "philosophy", "category_label": "哲学", "keywords": ["第一性原理", "思想实验", " dialectic", "奥卡姆剃刀", "思想实验", "忒修斯之船", "电车难题", "第一性原理思考", "first principles"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::phil_methods'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '276bbf48-fa3c-52ef-b946-870bccf5d240', '6dd4813b-6fe3-568e-88c0-ec6fd091e2b4', 'psych_philosophy', '思辨方法：第一性原理、思想实验与辩证追问', 'psych_philosophy/phil_methods.md',
    'text/markdown', '.md', '65b241cdf328522c0bef3d9e37746f25814303ebf08a8ff070b23143634259a0', decode('2320e6809de8bea8e696b9e6b395efbc9ae7acace4b880e680a7e58e9fe79086e38081e6809de683b3e5ae9ee9aa8ce4b88ee8bea9e8af81e8bfbde997ae0a0ae5b8b8e794a8e6809de8bea8e5b7a5e585b7e7aeb1efbc9a0a2d20e7acace4b880e680a7e58e9fe79086efbc88e4ba9ae9878ce5a3abe5a49ae5beb7efbc9ae6af8fe4b8aae7b3bbe7bb9fe4b8ade5ad98e59ca8e69c80e59fbae69cace79a84e591bde9a298e68896e58187e8aebeefbc8ce4b88de883bde8a2abe79c81e795a5e68896e8bf9de58f8defbc9be9a9ace696afe5858be68ea8e5b9bfefbc89efbc9ae68a8ae997aee9a298e68b86e8a7a3e588b0e4b88de58fafe5868de9aa8ce8af81e79a84e59fbae7a180e4ba8be5ae9eefbc8ce5868de4bb8ee99bb6e9878de69e84e696b9e6a188efbc8ce7bb95e5bc80e3808ce588abe4babae983bde8bf99e6a0b7e5819ae3808de79a84e7b1bbe6af94e68ea8e79086efbc9b0a2d20e6809de683b3e5ae9ee9aa8cefbc9ae88eb1e5b883e5b0bce88ca82fe5858be68b89e5858be3808ce58fafe883bde4b896e7958ce3808de8aebae8af81efbc9be5bf92e4bfaee696afe4b98be888b9efbc88e69bbfe68da2e585a8e983a8e983a8e4bbb6e5908ee8bf98e698afe58e9fe888b9e59097e28692e8baabe4bbbd3de5bda2e5bc8fe8bf98e698afe789a9e8b4a8e8bf9ee7bbade680a7efbc9fefbc89efbc9be794b5e8bda6e99abee9a298efbc88e58a9fe588a9e4b8bbe4b989e8aea1e7ae9720767320e4b989e58aa1e8aebae7a681e4bba4e79a84e586b2e7aa81e5b195e7a4baefbc89efbc9be8909de4b89de5b08fe5a790e688bfe997b42fe78e9be4b8bde79a84e688bfe997b4efbc88e79fa5e8af86e698afe590a6e8b685e587bae789a9e79086e4ba8be5ae9ee28094e28094e6849fe58f97e8b4a8207175616c6961efbc89efbc9b0a2d20e8bea9e8af81e8bfbde997aeefbc88e9bb91e6a0bce5b094e5bc8fe6ada32de58f8d2de59088efbc89efbc9ae5afb9e4bbbbe4bd95e591bde9a298e4b8bbe58aa8e5afbbe689bee585b6e58f8de4be8be4b88ee5afb9e7ab8be99da2efbc8ce59ca8e5bca0e58a9be4b8ade5be97e588b0e58c85e590abe58f8ce696b9e79a84e69bb4e4b8b0e5af8ce7bb93e8aebaefbc9be88b8fe6a0bce68b89e5ba95e5bc8fe5ae9ae4b989e8bfbde997aeefbc88e8a7817068696c5f736f637261746573efbc89efbc9b0a2d20e5a5a5e58da1e5a786e58983e58880efbc9ae5a682e697a0e5bf85e8a681efbc8ce58bbfe5a29ee5ae9ee4bd93e28094e28094e7ab9ee4ba89e8a7a3e9878ae4b8ade98089e58187e8aebee69c80e5b091e88085efbc88e6b3a8e6848fefbc9ae698afe696b9e6b395e8aebae5818fe5a5bdefbc8ce4b88de698afe79c9fe79086e4bf9de8af81efbc89efbc9b0a2d20e5ae9ae4b989e59b9be58886e6b395efbc88e69f8fe68b89e59bbee3808ae699bae88085e7af87e3808befbc89efbc9ae58886e997a8e588abe7b1bbe28692e689bee585b1e5908ce782b9e28692e689bee5b7aee5bc82e782b9e28692e68c89e69cace8b4a8e5b19ee58aa0e7a78de5b7aee5ae9ae4b989efbc9b0a2d20e5bd92e8b0ace6b395efbc9ae58187e8aebee5afb9e696b9e591bde9a298e4b8bae79c9fefbc8ce68ea8e587bae79f9be79bbeefbc8ce69585e58e9fe591bde9a298e58187e380820a0ae5ba94e794a8efbc9ae586b3e7ad96e5898de58588e58897e3808ce68891e7a1aee79fa5e4b8bae79c9fe79a84e59fbae7a180e4ba8be5ae9ee3808de6b885e58d95efbc9be8aebee8aea1e6b58be8af95e697b6e69e84e980a0e69e81e7abafe6a188e4be8befbc88e8beb9e7958ce69da1e4bbb6efbc89e6a380e9aa8ce8a784e58899efbc9be4b8a4e4b8aae79086e8aebae7ab9ee4ba89e697b6e6af94e8be83e8b081e79a84e8a7a3e9878ae58187e8aebee69bb4e5b091e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae7b1bbe6af94e68ea8e79086e5bfabe4bd86e7bba7e689bfe5818fe8a781efbc8ce7acace4b880e680a7e58e9fe79086e685a2e4bd86e9878de7bdaee6909ce7b4a2e7a9bae997b4efbc9be6809de683b3e5ae9ee9aa8ce698afe59ca8e88491e4b8ade8bf90e8a18ce4bd8ee68890e69cace6a8a1e68b9fefbc8ce794a8e69c80e5b08fe8aea4e79fa5e68890e69cace6a380e9aa8ce79bb4e8a789e79a84e7a8b3e5ae9ae680a7efbc9be6ada32de58f8d2de59088e698afe79f9be79bbee9a9b1e58aa8e79a84e6a682e5bfb5e6bc94e58c96e28094e28094e6a682e5bfb5e59ca8e58f8de4be8be58e8be58a9be4b88be8a2abe8bfabe7b2bee58c96e380820a', 'hex'),
    1701, 609,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_methods'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '44f0514c-0812-56d0-ab96-24334080cbda', '276bbf48-fa3c-52ef-b946-870bccf5d240', '6dd4813b-6fe3-568e-88c0-ec6fd091e2b4', 'psych_philosophy', 0, '哲学·思辨方法：第一性原理、思想实验与辩证追问',
    NULL, NULL, 0, 509,
    '# 思辨方法：第一性原理、思想实验与辩证追问

常用思辨工具箱：
- 第一性原理（亚里士多德：每个系统中存在最基本的命题或假设，不能被省略或违反；马斯克推广）：把问题拆解到不可再验证的基础事实，再从零重构方案，绕开「别人都这样做」的类比推理；
- 思想实验：莱布尼茨/克拉克「可能世界」论证；忒修斯之船（替换全部部件后还是原船吗→身份=形式还是物质连续性？）；电车难题（功利主义计算 vs 义务论禁令的冲突展示）；萝丝小姐房间/玛丽的房间（知识是否超出物理事实——感受质 qualia）；
- 辩证追问（黑格尔式正-反-合）：对任何命题主动寻找其反例与对立面，在张力中得到包含双方的更丰富结论；苏格拉底式定义追问（见phil_socrates）；
- 奥卡姆剃刀：如无必要，勿增实体——竞争解释中选假设最少者（注意：是方法论偏好，不是真理保证）；
- 定义四分法（柏拉图《智者篇》）：分门别类→找共同点→找差异点→按本质属加种差定义；
- 归谬法：假设对方命题为真，推出矛盾，故原命题假。

应用：决策前先列「我确知为真的基础事实」清单；设计测试时构造极端案例（边界条件）检验规则；两个理论竞争时比较谁的解释假设更少。', '# 思辨方法：第一性原理、思想实验与辩证追问

常用思辨工具箱：
- 第一性原理（亚里士多德：每个系统中存在最基本的命题或假设，不能被省略或违反；马斯克推广）：把问题拆解到不可再验证的基础事实，再从零重构方案，绕开「别人都这样做」的类比推理；
- 思想实验：莱布尼茨/克拉克「可能世界」论证；忒修斯之船（替换全部部件后还是原船吗→身份=形式还是物质连续性？）；电车难题（功利主义计算 vs 义务论禁令的冲突展示）；萝丝小姐房间/玛丽的房间（知识是否超出物理事实——感受质 qualia）；
- 辩证追问（黑格尔式正-反-合）：对任何命题主动寻找其反例与对立面，在张力中得到包含双方的更丰富结论；苏格拉底式定义追问（见phil_socrates）；
- 奥卡姆剃刀：如无必要，勿增实体——竞争解释中选假设最少者（注意：是方法论偏好，不是真理保证）；
- 定义四分法（柏拉图《智者篇》）：分门别类→找共同点→找差异点→按本质属加种差定义；
- 归谬法：假设对方命题为真，推出矛盾，故原命题假。

应用：决策前先列「我确知为真的基础事实」清单；设计测试时构造极端案例（边界条件）检验规则；两个理论竞争时比较谁的解释假设更少。
第一性原理 思想实验  dialectic 奥卡姆剃刀 思想实验 忒修斯之船 电车难题 第一性原理思考 first principles', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_methods',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '第一性原理', '思想实验', ' dialectic', '奥卡姆剃刀', '思想实验', '忒修斯之船', '电车难题', '第一性原理思考']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '82485d54-a7f9-51e8-a0e8-14ea45103957', '276bbf48-fa3c-52ef-b946-870bccf5d240', '6dd4813b-6fe3-568e-88c0-ec6fd091e2b4', 'psych_philosophy', 1, '原理',
    NULL, NULL, 511, 609,
    '## 原理

原理：类比推理快但继承偏见，第一性原理慢但重置搜索空间；思想实验是在脑中运行低成本模拟，用最小认知成本检验直觉的稳定性；正-反-合是矛盾驱动的概念演化——概念在反例压力下被迫精化。', '## 原理

原理：类比推理快但继承偏见，第一性原理慢但重置搜索空间；思想实验是在脑中运行低成本模拟，用最小认知成本检验直觉的稳定性；正-反-合是矛盾驱动的概念演化——概念在反例压力下被迫精化。
第一性原理 思想实验  dialectic 奥卡姆剃刀 思想实验 忒修斯之船 电车难题 第一性原理思考 first principles', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#phil_methods',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:philosophy', 'category_label:哲学', '第一性原理', '思想实验', ' dialectic', '奥卡姆剃刀', '思想实验', '忒修斯之船', '电车难题', '第一性原理思考']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 认知偏差：启发式与系统性偏离
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'e437b82f-98be-5139-bbd1-f8598f0277fb', 'psych_philosophy', 'REFERENCE', '认知偏差：启发式与系统性偏离', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    '2ad72d934cab27d19608eb0c8b34fa8703c43a8b37a725388792e6983e9e3544', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_cognitive_bias',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["认知偏差", "启发式", "锚定效应", "可得性", "确认偏差", "损失厌恶", "邓宁-克鲁格", "卡尼曼", "系统1", "系统2", "cognitive bias", "anchoring"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_cognitive_bias'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '60a53ea3-edfd-5ef6-9848-2e741d46f356', 'e437b82f-98be-5139-bbd1-f8598f0277fb', 'psych_philosophy', '认知偏差：启发式与系统性偏离', 'psych_philosophy/psych_cognitive_bias.md',
    'text/markdown', '.md', '2ad72d934cab27d19608eb0c8b34fa8703c43a8b37a725388792e6983e9e3544', decode('2320e8aea4e79fa5e5818fe5b7aeefbc9ae590afe58f91e5bc8fe4b88ee7b3bbe7bb9fe680a7e5818fe7a6bb0a0ae58da1e5b0bce69bbce3808ae6809de88083efbc8ce5bfabe4b88ee685a2e3808befbc9ae7b3bbe7bb9f31e5bfabe9809fe887aae58aa8e38081e88194e683b3e5bc8fefbc9be7b3bbe7bb9f32e7bc93e685a2e8b4b9e58a9be38081e8a784e58899e5bc8fe38082e5a49ae695b0e588a4e696ade794b1e7b3bbe7bb9f31e7bb99e587bae590afe58f91e5bc8fe68db7e5be84efbc8ce58fafe9a284e6b58be59cb0e5818fe7a6bbe980bbe8be91e4b88ee7bb9fe8aea1efbc9a0a2d20e9949ae5ae9ae69588e5ba94efbc9ae58588e587bae78eb0e79a84e695b0e5ad97e9949ae5ae9ae5908ee7bbade4bcb0e8aea1efbc885370696e6e6572e8bdaee79b98e5ae9ee9aa8cefbc9ae5b9b8e8bf90e8bdaee79b98e5819ce588b03130e688963235efbc8ce698bee89197e68aace9ab98e5afb9e99d9ee6b4b2e59bbde5aeb6e695b0e59ca8e99d9ee6b4b2e58da0e6af94e79a84e4bcb0e8aea1efbc89efbc9b0a2d20e58fafe5be97e680a7e590afe58f91e5bc8fefbc9ae8b68ae5aeb9e69893e683b3e8b5b7e79a84e4be8be5ad90e8b68ae8a2abe588a4e696ade4b8bae5b8b8e8a781efbc88e79c8be5a49ae4ba86e7a9bae99abee696b0e997bbe5b0b1e9ab98e4bcb0e9a39ee8a18ce9a38ee999a9efbc89efbc9b0a2d20e4bba3e8a1a8e680a7e590afe58f91e5bc8fefbc9ae587ade79bb8e4bcbce680a7e588a4e696ade6a682e78e87efbc8ce5bfbde795a5e59fbae78e87efbc88626173652072617465efbc89efbc9b0a2d20e7a1aee8aea4e5818fe5b7aeefbc9ae58faae6909ce99b86e694afe68c81e5b7b2e69c89e8a782e782b9e79a84e8af81e68daeefbc8ce9aa8ce8af81e680a7e6a380e9aa8ce58f96e4bba3e99a8fe69cbae6a380e9aa8cefbc9b0a2d20e68d9fe5a4b1e58e8ce681b6efbc9ae68d9fe5a4b1e79a84e5bf83e79086e9878de9878fe7baa6e4b8bae7ad89e9878fe694b6e79b8ae79a8432e5808defbc88e5898de699afe79086e8aebaefbc8ce4bbb7e580bce587bde695b0e59ca8e68d9fe5a4b1e4bea7e69bb4e999a1efbc89efbc9b0a2d20e6a186e69eb6e69588e5ba94efbc9ae3808ce5ad98e6b4bbe78e87393025e3808d7673e3808ce6adbbe4baa1e78e87313025e3808de5bc95e58f91e4b88de5908ce98089e68ba9efbc9b0a2d20e5908ee8a781e4b98be6988eefbc9ae4ba8be5908ee8a789e5be97e3808ce697a9e5b0b1e79fa5e98193e3808defbc8ce689ade69bb2e5afb9e4b896e7958ce58fafe9a284e6b58be680a7e79a84e887aae68891e8af84e4bcb0efbc9b0a2d20e98293e5ae812de5858be9b281e6a0bce69588e5ba94efbc9ae883bde58a9be69c80e4bd8ee88085e9ab98e4bcb0e887aae5b7b1efbc88e58583e8aea4e79fa5e4b88de8b6b3e28094e28094e8af86e588abe99499e8afafe68980e99c80e79a84e68a80e883bde681b0e698afe7bcbae4b98fe79a84e68a80e883bdefbc89e380820a0ae5ba94e794a8efbc9ae8b088e588a42fe68aa5e4bbb7e58588e6898be587bae9949aefbc9be9878de8a681e586b3e7ad96e5bcbae588b6e3808ce689bee58f8de8af81e3808defbc9be8af84e4bcb0e9a38ee999a9e58588e69fa5e59fbae78e87e695b0e68daee8808ce99d9ee683b3e8b5b7e79a84e7949fe58aa8e6a188e4be8befbc9be68a8ae3808ce68d9fe5a4b1e6a186e69eb6e3808de694b9e58699e68890e3808ce694b6e79b8ae6a186e69eb6e3808de5868de586b3e7ad96e4b880e6aca1e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae590afe58f91e5bc8fe59ca8e8bf9be58c96e4b88ae9ab98e69588e28094e28094e5a4a7e5a49ae695b0e697a5e5b8b8e588a4e696ade794a8e68db7e5be84e8b6b3e5a49fe5a5bdefbc8ce58faae59ca8e7bb9fe8aea1e680a7e38081e4b880e6aca1e680a7e38081e5a4a7e695b0e59cbae699afe4b8ade7b3bbe7bb9fe680a7e587bae99499efbc9be5818fe5b7aee4b88de698af2073747570696469747920e8808ce698afe9bb98e8aea4e69eb6e69e84efbc8ce6a0a1e6ada3e99da0e588bbe6848fe590afe58aa8e7b3bbe7bb9f32efbc88e6a380e69fa5e8a1a8e38081e5a496e983a8e8a786e8a792e38081e9a284e8aebee58f8de8af81e6b581e7a88befbc89e380820a', 'hex'),
    1605, 591,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_cognitive_bias'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '8856754d-8f61-5c6d-acfb-0510b529c30f', '60a53ea3-edfd-5ef6-9848-2e741d46f356', 'e437b82f-98be-5139-bbd1-f8598f0277fb', 'psych_philosophy', 0, '心理学·认知偏差：启发式与系统性偏离',
    NULL, NULL, 0, 482,
    '# 认知偏差：启发式与系统性偏离

卡尼曼《思考，快与慢》：系统1快速自动、联想式；系统2缓慢费力、规则式。多数判断由系统1给出启发式捷径，可预测地偏离逻辑与统计：
- 锚定效应：先出现的数字锚定后续估计（Spinner轮盘实验：幸运轮盘停到10或25，显著抬高对非洲国家数在非洲占比的估计）；
- 可得性启发式：越容易想起的例子越被判断为常见（看多了空难新闻就高估飞行风险）；
- 代表性启发式：凭相似性判断概率，忽略基率（base rate）；
- 确认偏差：只搜集支持已有观点的证据，验证性检验取代随机检验；
- 损失厌恶：损失的心理重量约为等量收益的2倍（前景理论，价值函数在损失侧更陡）；
- 框架效应：「存活率90%」vs「死亡率10%」引发不同选择；
- 后见之明：事后觉得「早就知道」，扭曲对世界可预测性的自我评估；
- 邓宁-克鲁格效应：能力最低者高估自己（元认知不足——识别错误所需的技能恰是缺乏的技能）。

应用：谈判/报价先手出锚；重要决策强制「找反证」；评估风险先查基率数据而非想起的生动案例；把「损失框架」改写成「收益框架」再决策一次。', '# 认知偏差：启发式与系统性偏离

卡尼曼《思考，快与慢》：系统1快速自动、联想式；系统2缓慢费力、规则式。多数判断由系统1给出启发式捷径，可预测地偏离逻辑与统计：
- 锚定效应：先出现的数字锚定后续估计（Spinner轮盘实验：幸运轮盘停到10或25，显著抬高对非洲国家数在非洲占比的估计）；
- 可得性启发式：越容易想起的例子越被判断为常见（看多了空难新闻就高估飞行风险）；
- 代表性启发式：凭相似性判断概率，忽略基率（base rate）；
- 确认偏差：只搜集支持已有观点的证据，验证性检验取代随机检验；
- 损失厌恶：损失的心理重量约为等量收益的2倍（前景理论，价值函数在损失侧更陡）；
- 框架效应：「存活率90%」vs「死亡率10%」引发不同选择；
- 后见之明：事后觉得「早就知道」，扭曲对世界可预测性的自我评估；
- 邓宁-克鲁格效应：能力最低者高估自己（元认知不足——识别错误所需的技能恰是缺乏的技能）。

应用：谈判/报价先手出锚；重要决策强制「找反证」；评估风险先查基率数据而非想起的生动案例；把「损失框架」改写成「收益框架」再决策一次。
认知偏差 启发式 锚定效应 可得性 确认偏差 损失厌恶 邓宁-克鲁格 卡尼曼 系统1 系统2 cognitive bias anchoring', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_cognitive_bias',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '认知偏差', '启发式', '锚定效应', '可得性', '确认偏差', '损失厌恶', '邓宁-克鲁格', '卡尼曼']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '58e22404-591c-5bb5-9f39-82f75d34e900', '60a53ea3-edfd-5ef6-9848-2e741d46f356', 'e437b82f-98be-5139-bbd1-f8598f0277fb', 'psych_philosophy', 1, '原理',
    NULL, NULL, 484, 591,
    '## 原理

原理：启发式在进化上高效——大多数日常判断用捷径足够好，只在统计性、一次性、大数场景中系统性出错；偏差不是 stupidity 而是默认架构，校正靠刻意启动系统2（检查表、外部视角、预设反证流程）。', '## 原理

原理：启发式在进化上高效——大多数日常判断用捷径足够好，只在统计性、一次性、大数场景中系统性出错；偏差不是 stupidity 而是默认架构，校正靠刻意启动系统2（检查表、外部视角、预设反证流程）。
认知偏差 启发式 锚定效应 可得性 确认偏差 损失厌恶 邓宁-克鲁格 卡尼曼 系统1 系统2 cognitive bias anchoring', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_cognitive_bias',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '认知偏差', '启发式', '锚定效应', '可得性', '确认偏差', '损失厌恶', '邓宁-克鲁格', '卡尼曼']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 情绪理论：认知评价先行
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'cf8ddf3b-da8b-5817-a152-9ed839de1c8b', 'psych_philosophy', 'REFERENCE', '情绪理论：认知评价先行', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    'bff23830b316e8584e8a8ea8af5e5efddea7c73dbfac97082d414f24ae2d58ae', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_emotion_theory',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["情绪理论", "拉扎勒斯", "认知评价", "沙赫特", "两因素", "詹姆斯-兰格", "情绪建构", "appraisal", "Lazarus"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_emotion_theory'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '560b5bfd-7315-5a0c-b176-f31d29e24a4c', 'cf8ddf3b-da8b-5817-a152-9ed839de1c8b', 'psych_philosophy', '情绪理论：认知评价先行', 'psych_philosophy/psych_emotion_theory.md',
    'text/markdown', '.md', 'bff23830b316e8584e8a8ea8af5e5efddea7c73dbfac97082d414f24ae2d58ae', decode('2320e68385e7bbaae79086e8aebaefbc9ae8aea4e79fa5e8af84e4bbb7e58588e8a18c0a0ae4b8bbe6b581e68385e7bbaae79086e8aebae8b0b1e7b3bbefbc9a0a2d20e8a9b9e5a786e696af2de585b0e6a0bcefbc9ae7949fe79086e58f8de5ba94e58588e8a18cefbc8ce3808ce68891e4bbace59ba0e4b8bae58f91e68a96e68980e4bba5e5aeb3e68095e3808de28094e28094e68385e7bbaae58db3e5afb9e8baabe4bd93e58f98e58c96e79a84e79fa5e8a789efbc88e5b7b2e8a2abe983a8e58886e4bfaee6ada3efbc9ae99da2e983a8e58f8de9a688e5ae9ee9aa8ce698bee7a4bae8a1a8e68385e58fafe5beaee8b083e68385e7bbaae5bcbae5baa6efbc89efbc9b0a2d20e59d8ee5869c2de5b7b4e5beb7efbc9ae68385e7bbaae4b88ee7949fe79086e58f8de5ba94e5908ce697b6e58f91e7949fefbc8ce794b1e4b898e88491e5908ce6ada5e5a484e79086efbc8ce58685e8848fe6849fe8a789e4b88de8b6b3e4bba5e4baa7e7949fe68385e7bbaaefbc9b0a2d20e6b299e8b5abe789b92de8be9be6a0bce4b8a4e59ba0e7b4a0e79086e8aebaefbc9ae68385e7bbaaefbc9de7949fe79086e594a4e98692efbc8be8aea4e79fa5e6a087e7adbeefbc9be5908ce4b880e594a4e98692e58fafe8a2abe6a087e8aeb0e4b8bae68190e683a7e68896e585b4e5a58befbc88e5908ae6a1a5e5ae9ee9aa8ce79a84e5bd92e59ba0e78988e69cacefbc89efbc9b0a2d20e68b89e6898ee58b92e696afe8aea4e79fa5e8af84e4bbb7e79086e8aebaefbc88e4b8bbe6b581efbc89efbc9ae68385e7bbaae4b88de698afe4ba8be4bbb6e79bb4e68ea5e5bc95e8b5b7efbc8ce8808ce698afe8af84e4bbb7efbc8861707072616973616cefbc89e79a84e7bb93e69e9ce28094e28094e5889de7baa7e8af84e4bbb7efbc88e8bf99e8b79fe68891e69c89e585b3e59097efbc9fe698afe5a881e883812fe68c91e688982fe4bca4e5aeb3efbc9fefbc89e38081e6aca1e7baa7e8af84e4bbb7efbc88e68891e883bde5ba94e5afb9e59097efbc9fefbc89e38081e6a087e58786e8af84e4bbb7efbc88e7aca6e59088e68891e79a84e79baee6a087e4b88ee4bbb7e580bce8a782e59097efbc9fefbc89efbc9be4b88de5908ce8af84e4bbb7e6a8a1e5bc8fe4baa7e7949fe4b88de5908ce68385e7bbaaefbc9ae5908ce4b880e3808ce5bf83e8b7b3e58aa0e9809fe3808defbc8ce8af84e4bbb7e4b8bae5a881e88381e28692e784a6e89991efbc8ce8af84e4bbb7e4b8bae68c91e68898e28692e585b4e5a58befbc9b0a2d20e68385e7bbaae5bbbae69e84e8aebaefbc88e5b7b4e7919ee789b9efbc89efbc9ae68385e7bbaae698afe5a4a7e88491e794a8e6a682e5bfb5efbc88e5a682e3808ce784a6e89991e3808de3808ce684a4e68092e3808defbc89e5afb9e6849fe8a789e69d90e69699e5819ae587bae79a84e88c83e795b4e58c96e9a284e6b58befbc8ce4b88de5ad98e59ca820756e6976657273616c6c7920666978656420e79a84e68385e7bbaae68c87e7bab9e380820a0ae5ba94e794a8efbc9ae68385e7bbaae9a38ee69ab4e697b6e68f92e585a5e8af84e4bbb7e997aee58fa5e28094e28094e3808ce68891e59ca8e68a8ae5ae83e8af84e4bbb7e68890e4bb80e4b988efbc9fe5a881e88381e8bf98e698afe68c91e68898efbc9fe68891e68b85e5bf83e79a84e585b7e4bd93e7bb93e69e9ce698afe4bb80e4b988efbc9fe3808defbc9be5afb9e5908ce4b880e7949fe79086e594a4e98692e9878de696b0e8b4b4e6a087e7adbeefbc88e7b4a7e5bca0e28692e585b4e5a58befbc89e58fafe694b9e58f98e4bd93e9aa8ce380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae588bae6bf80e4b88ee68385e7bbaae4b98be997b4e5ad98e59ca8e8aea4e79fa5e4b8ade4bb8be5b182efbc88e8af84e4bbb7efbc89efbc8ce4b8ade4bb8be58fafe8a2abe8a789e5af9fe5928ce9878de8af84e28094e28094e8bf99e698afe8aea4e79fa5e8a18ce4b8bae79697e6b395e4b88ee3808ce8aea4e79fa5e9878de8af84e3808de68385e7bbaae8b083e88a82e7ad96e795a5e79a84e79086e8aebae59fbae7a180efbc88e8a78173656c665f656d6f74696f6e5f726567756c6174696f6eefbc89efbc9be68385e7bbaae698afe8baabe4bd93e78ab6e68081c397e6a682e5bfb5e6a087e7adbee79a84e69e84e980a0e789a9efbc8ce59ba0e6ada4e694b9e58f98e6a087e7adbee68896e694b9e58f98e8af84e4bbb7e983bde883bde694b9e58f98e68385e7bbaae380820a', 'hex'),
    1671, 614,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_emotion_theory'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '4d1f3c35-24e3-54ab-8803-b964da5e785a', '560b5bfd-7315-5a0c-b176-f31d29e24a4c', 'cf8ddf3b-da8b-5817-a152-9ed839de1c8b', 'psych_philosophy', 0, '心理学·情绪理论：认知评价先行',
    NULL, NULL, 0, 483,
    '# 情绪理论：认知评价先行

主流情绪理论谱系：
- 詹姆斯-兰格：生理反应先行，「我们因为发抖所以害怕」——情绪即对身体变化的知觉（已被部分修正：面部反馈实验显示表情可微调情绪强度）；
- 坎农-巴德：情绪与生理反应同时发生，由丘脑同步处理，内脏感觉不足以产生情绪；
- 沙赫特-辛格两因素理论：情绪＝生理唤醒＋认知标签；同一唤醒可被标记为恐惧或兴奋（吊桥实验的归因版本）；
- 拉扎勒斯认知评价理论（主流）：情绪不是事件直接引起，而是评价（appraisal）的结果——初级评价（这跟我有关吗？是威胁/挑战/伤害？）、次级评价（我能应对吗？）、标准评价（符合我的目标与价值观吗？）；不同评价模式产生不同情绪：同一「心跳加速」，评价为威胁→焦虑，评价为挑战→兴奋；
- 情绪建构论（巴瑞特）：情绪是大脑用概念（如「焦虑」「愤怒」）对感觉材料做出的范畴化预测，不存在 universally fixed 的情绪指纹。

应用：情绪风暴时插入评价问句——「我在把它评价成什么？威胁还是挑战？我担心的具体结果是什么？」；对同一生理唤醒重新贴标签（紧张→兴奋）可改变体验。', '# 情绪理论：认知评价先行

主流情绪理论谱系：
- 詹姆斯-兰格：生理反应先行，「我们因为发抖所以害怕」——情绪即对身体变化的知觉（已被部分修正：面部反馈实验显示表情可微调情绪强度）；
- 坎农-巴德：情绪与生理反应同时发生，由丘脑同步处理，内脏感觉不足以产生情绪；
- 沙赫特-辛格两因素理论：情绪＝生理唤醒＋认知标签；同一唤醒可被标记为恐惧或兴奋（吊桥实验的归因版本）；
- 拉扎勒斯认知评价理论（主流）：情绪不是事件直接引起，而是评价（appraisal）的结果——初级评价（这跟我有关吗？是威胁/挑战/伤害？）、次级评价（我能应对吗？）、标准评价（符合我的目标与价值观吗？）；不同评价模式产生不同情绪：同一「心跳加速」，评价为威胁→焦虑，评价为挑战→兴奋；
- 情绪建构论（巴瑞特）：情绪是大脑用概念（如「焦虑」「愤怒」）对感觉材料做出的范畴化预测，不存在 universally fixed 的情绪指纹。

应用：情绪风暴时插入评价问句——「我在把它评价成什么？威胁还是挑战？我担心的具体结果是什么？」；对同一生理唤醒重新贴标签（紧张→兴奋）可改变体验。
情绪理论 拉扎勒斯 认知评价 沙赫特 两因素 詹姆斯-兰格 情绪建构 appraisal Lazarus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_emotion_theory',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '情绪理论', '拉扎勒斯', '认知评价', '沙赫特', '两因素', '詹姆斯-兰格', '情绪建构', 'appraisal']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'f29ba462-425a-58c5-8efd-fb3a093d3934', '560b5bfd-7315-5a0c-b176-f31d29e24a4c', 'cf8ddf3b-da8b-5817-a152-9ed839de1c8b', 'psych_philosophy', 1, '原理',
    NULL, NULL, 485, 614,
    '## 原理

原理：刺激与情绪之间存在认知中介层（评价），中介可被觉察和重评——这是认知行为疗法与「认知重评」情绪调节策略的理论基础（见self_emotion_regulation）；情绪是身体状态×概念标签的构造物，因此改变标签或改变评价都能改变情绪。', '## 原理

原理：刺激与情绪之间存在认知中介层（评价），中介可被觉察和重评——这是认知行为疗法与「认知重评」情绪调节策略的理论基础（见self_emotion_regulation）；情绪是身体状态×概念标签的构造物，因此改变标签或改变评价都能改变情绪。
情绪理论 拉扎勒斯 认知评价 沙赫特 两因素 詹姆斯-兰格 情绪建构 appraisal Lazarus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_emotion_theory',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '情绪理论', '拉扎勒斯', '认知评价', '沙赫特', '两因素', '詹姆斯-兰格', '情绪建构', 'appraisal']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 记忆规律：遗忘曲线、间隔效应与记忆重构
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '96abd94d-8669-5422-afbd-849dc61f5b9a', 'psych_philosophy', 'REFERENCE', '记忆规律：遗忘曲线、间隔效应与记忆重构', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    '8401cae0b81974d58b31429713b1e25032efa53c6f9ce7b58ac1bfc552743d73', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_memory',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["记忆", "遗忘曲线", "艾宾浩斯", "间隔效应", "测试效应", "系列位置效应", "虚假记忆", "间隔重复", "Ebbinghaus"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_memory'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'd93f11f2-1748-5eaa-9332-5d01fda67e29', '96abd94d-8669-5422-afbd-849dc61f5b9a', 'psych_philosophy', '记忆规律：遗忘曲线、间隔效应与记忆重构', 'psych_philosophy/psych_memory.md',
    'text/markdown', '.md', '8401cae0b81974d58b31429713b1e25032efa53c6f9ce7b58ac1bfc552743d73', decode('2320e8aeb0e5bf86e8a784e5be8befbc9ae98197e5bf98e69bb2e7babfe38081e997b4e99a94e69588e5ba94e4b88ee8aeb0e5bf86e9878de69e840a0ae8b5abe5b094e69bbcc2b7e889bee5aebee6b5a9e696afefbc8831383835efbc89e794a8e697a0e6848fe4b989e99fb3e88a82e887aae68891e5ae9ee9aa8ce7bb98e588b6e98197e5bf98e69bb2e7babfefbc9a3230e58886e9929fe5908ee4bb85e8aeb0e5be97e7baa6353825efbc8c31e5a4a9e5908ee7baa6333325efbc8c36e5a4a9e5908ee7baa6323525e28094e28094e98197e5bf98e58588e5bfabe5908ee685a2e380820ae8a2abe58f8de5a48de9aa8ce8af81e79a84e8a784e5be8befbc9a0a2d20e997b4e99a94e69588e5ba94efbc8873706163696e6720656666656374efbc89efbc9ae58886e695a3e5ada6e4b9a0e698bee89197e4bc98e4ba8ee99b86e4b8ade7aa81e587bbefbc8ce5908ce6a0b7e79a84e680bbe697b6e995bfefbc8ce997b4e99a94e5a48de4b9a0e4bf9de79599e78e87e69bb4e9ab98efbc9b0a2d20e6b58be8af95e69588e5ba94efbc88e68f90e58f96e7bb83e4b9a0efbc89efbc9ae4b8bbe58aa8e59b9ee5bf86e6af94e58f8de5a48de99885e8afbbe8aeb0e5be97e69bb4e789a2e28094e28094e3808ce68f90e58f96e3808de69cace8baabe5b0b1e698af207374726f6e67657374206c6561726e696e67206576656e74efbc9b0a2d20e7b3bbe58897e4bd8de7bdaee69588e5ba94efbc9ae5ba8fe58897e9a696e5b0bee8aeb0e5be97e5a49aefbc88e9a696e7abafe28692e995bfe697b6e8aeb0e5bf86efbc8ce8bf91e7abafe28692e5b7a5e4bd9ce8aeb0e5bf86efbc89efbc8ce4b8ade997b4e69c80e5b091efbc9b0a2d20e7949fe68890e69588e5ba94efbc9ae887aae5b7b1e7949fe68890e79a84e58685e5aeb9efbc88e8a7a3e9878ae38081e4be8be5ad90e38081e997aee9a298efbc89e6af94e99885e8afbbe79a84e58685e5aeb9e8aeb0e5be97e5a5bdefbc9b0a2d20e58aa0e5b7a5e6b7b1e5baa6efbc88437261696b2026204c6f636b68617274efbc89efbc9ae585b3e6b3a8e6848fe4b989e4b88ee585b3e88194e79a84e58aa0e5b7a5e6af94e585b3e6b3a8e8a1a8e99da2e5bda2e5bc8fefbc88e5ad97e5bda2e38081e68abce99fb5efbc89e8aeb0e5be97e789a2efbc9b0a2d20e8999ae58187e8aeb0e5bf86efbc884c6f66747573efbc89efbc9ae99499e8afafe4bfa1e681afe58fafe6a48de585a5e8aeb0e5bf86e28094e28094e3808ce6929ee8bda6e3808d7673e3808ce6929ee4b88ae3808de4b880e8af8de69bbfe68da2e698bee89197e694b9e58f98e4ba8be5908ee4bcb0e8aea1efbc9be997aae58589e781afe8aeb0e5bf86efbc88e9878de5a4a7e4ba8be4bbb6efbc89e887aae4bfa1e9ab98e4bd86e4b88de69bb4e58786e7a1aeefbc9b0a2d20e78ab6e68081e4be9de8b5962fe68385e5a283e4be9de8b596e8aeb0e5bf86efbc9ae4b88ee5ada6e4b9a0e697b6e79bb8e5908ce79a84e78ab6e68081efbc88e68385e7bbaae38081e78eafe5a283efbc89e68f90e58f96e69bb4e5a5bde380820a0ae5ba94e794a8efbc9ae5a48de4b9a0e794a8e3808ce997b4e99a942be887aae6b58be3808de8808ce99d9ee9878de8afbbefbc9be5ada6e696b0e4b89ce8a5bfe7ab8be588bbe794a8e887aae5b7b1e79a84e8af9de980a0e4b880e4b8aae4be8be5ad90efbc9be5afb9e3808ce68891e6b885e6a59ae8aeb0e5be97e3808de79a84e586b2e7aa81e8aeb0e5bf86e4bf9de68c81e8ada6e68395efbc88e5b0a4e585b6e8a2abe68f90e997aee696b9e5bc8fe69a97e7a4bae5908eefbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae8aeb0e5bf86e698afe9878de69e84e680a7e8808ce99d9ee5bd95e5838fe5bc8fe28094e28094e6af8fe6aca1e68f90e58f96e983bde4bc9ae694b9e58699e5ad98e582a8efbc887265636f6e736f6c69646174696f6eefbc89efbc8ce59ba0e6ada4e3808ce5a48de4b9a0e3808de5ae9ee4b8bae69bb4e696b0efbc9be68f90e58f96e8b4b9e58a9befbc88646573697261626c6520646966666963756c7479efbc8ce59088e6848fe59bb0e99abeefbc89e8a7a6e58f91e69bb4e6b7b1e7bc96e7a081efbc9be98197e5bf98e698afe4b8bbe58aa8e79a84e8bf87e6bba4e69cbae588b6efbc8ce998b2e6ada2e5b9b2e689b0e5a086e7a7afe8808ce99d9ee58d95e7baafe8a1b0e5878fe380820a', 'hex'),
    1634, 647,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_memory'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '038c21a7-7d49-517d-978e-080f75db2147', 'd93f11f2-1748-5eaa-9332-5d01fda67e29', '96abd94d-8669-5422-afbd-849dc61f5b9a', 'psych_philosophy', 0, '心理学·记忆规律：遗忘曲线、间隔效应与记忆重构',
    NULL, NULL, 0, 520,
    '# 记忆规律：遗忘曲线、间隔效应与记忆重构

赫尔曼·艾宾浩斯（1885）用无意义音节自我实验绘制遗忘曲线：20分钟后仅记得约58%，1天后约33%，6天后约25%——遗忘先快后慢。
被反复验证的规律：
- 间隔效应（spacing effect）：分散学习显著优于集中突击，同样的总时长，间隔复习保留率更高；
- 测试效应（提取练习）：主动回忆比反复阅读记得更牢——「提取」本身就是 strongest learning event；
- 系列位置效应：序列首尾记得多（首端→长时记忆，近端→工作记忆），中间最少；
- 生成效应：自己生成的内容（解释、例子、问题）比阅读的内容记得好；
- 加工深度（Craik & Lockhart）：关注意义与关联的加工比关注表面形式（字形、押韵）记得牢；
- 虚假记忆（Loftus）：错误信息可植入记忆——「撞车」vs「撞上」一词替换显著改变事后估计；闪光灯记忆（重大事件）自信高但不更准确；
- 状态依赖/情境依赖记忆：与学习时相同的状态（情绪、环境）提取更好。

应用：复习用「间隔+自测」而非重读；学新东西立刻用自己的话造一个例子；对「我清楚记得」的冲突记忆保持警惕（尤其被提问方式暗示后）。', '# 记忆规律：遗忘曲线、间隔效应与记忆重构

赫尔曼·艾宾浩斯（1885）用无意义音节自我实验绘制遗忘曲线：20分钟后仅记得约58%，1天后约33%，6天后约25%——遗忘先快后慢。
被反复验证的规律：
- 间隔效应（spacing effect）：分散学习显著优于集中突击，同样的总时长，间隔复习保留率更高；
- 测试效应（提取练习）：主动回忆比反复阅读记得更牢——「提取」本身就是 strongest learning event；
- 系列位置效应：序列首尾记得多（首端→长时记忆，近端→工作记忆），中间最少；
- 生成效应：自己生成的内容（解释、例子、问题）比阅读的内容记得好；
- 加工深度（Craik & Lockhart）：关注意义与关联的加工比关注表面形式（字形、押韵）记得牢；
- 虚假记忆（Loftus）：错误信息可植入记忆——「撞车」vs「撞上」一词替换显著改变事后估计；闪光灯记忆（重大事件）自信高但不更准确；
- 状态依赖/情境依赖记忆：与学习时相同的状态（情绪、环境）提取更好。

应用：复习用「间隔+自测」而非重读；学新东西立刻用自己的话造一个例子；对「我清楚记得」的冲突记忆保持警惕（尤其被提问方式暗示后）。
记忆 遗忘曲线 艾宾浩斯 间隔效应 测试效应 系列位置效应 虚假记忆 间隔重复 Ebbinghaus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_memory',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '记忆', '遗忘曲线', '艾宾浩斯', '间隔效应', '测试效应', '系列位置效应', '虚假记忆', '间隔重复']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '8b66b8bb-3ccb-55e1-a801-4ff5b77014dd', 'd93f11f2-1748-5eaa-9332-5d01fda67e29', '96abd94d-8669-5422-afbd-849dc61f5b9a', 'psych_philosophy', 1, '原理',
    NULL, NULL, 522, 647,
    '## 原理

原理：记忆是重构性而非录像式——每次提取都会改写存储（reconsolidation），因此「复习」实为更新；提取费力（desirable difficulty，合意困难）触发更深编码；遗忘是主动的过滤机制，防止干扰堆积而非单纯衰减。', '## 原理

原理：记忆是重构性而非录像式——每次提取都会改写存储（reconsolidation），因此「复习」实为更新；提取费力（desirable difficulty，合意困难）触发更深编码；遗忘是主动的过滤机制，防止干扰堆积而非单纯衰减。
记忆 遗忘曲线 艾宾浩斯 间隔效应 测试效应 系列位置效应 虚假记忆 间隔重复 Ebbinghaus', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_memory',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '记忆', '遗忘曲线', '艾宾浩斯', '间隔效应', '测试效应', '系列位置效应', '虚假记忆', '间隔重复']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 动机：自我决定理论与心流
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '3391e376-33d3-50d7-a1e6-bcc4670c987f', 'psych_philosophy', 'REFERENCE', '动机：自我决定理论与心流', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    'ab67f58463f1e7fe729be21f639ca865fb5d0e944f0b3d5fc981c02d2802eb12', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_motivation',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["动机", "自我决定理论", "内在动机", "外在动机", "心流", "德西效应", "自主", "胜任", "胜任感", "归属感", "flow", "Self-Determination Theory"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_motivation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '0e4c2614-5c94-5176-bdc9-6876a7900f1a', '3391e376-33d3-50d7-a1e6-bcc4670c987f', 'psych_philosophy', '动机：自我决定理论与心流', 'psych_philosophy/psych_motivation.md',
    'text/markdown', '.md', 'ab67f58463f1e7fe729be21f639ca865fb5d0e944f0b3d5fc981c02d2802eb12', decode('2320e58aa8e69cbaefbc9ae887aae68891e586b3e5ae9ae79086e8aebae4b88ee5bf83e6b5810a0ae5beb7e8a5bfe4b88ee7919ee5ae89e79a84e887aae68891e586b3e5ae9ae79086e8aebaefbc88534454efbc89efbc9ae4babae7b1bbe58aa8e69cbae698afe887aae4b8bbe79a84e8bf9ee7bbade4bd93e28094e28094e5a496e983a8e8b083e88a82e28692e58685e69184e8b083e88a82efbc88e58685e7969a2f20707269646520e9a9b1e58aa8efbc89e28692e8aea4e5908ce8b083e88a82e28692e695b4e59088e8b083e88a82e28692e58685e59ca8e58aa8e69cbaefbc88e6b4bbe58aa8e69cace8baabe58db3e5a596e58ab1efbc89e380820ae4b889e5a4a7e59fbae69cace5bf83e79086e99c80e6b182efbc88e68980e69c89e69687e58c96e9809ae794a8efbc89efbc9a0a2d20e887aae4b8bbe6849fefbc886175746f6e6f6d79efbc89efbc9ae8a18ce4b8bae587bae4ba8ee887aae5b7b1e79a84e6848fe5bf97e4b88ee4bbb7e580bcefbc8ce8808ce99d9ee8a2abe88381e8bfabe28094e28094e6b3a8e6848fe887aae4b8bbe289a0e78bace7ab8befbc8ce4b99fe289a0e697a0e7bb93e69e84efbc9b0a2d20e8839ce4bbbbe6849fefbc88636f6d706574656e6365efbc89efbc9ae6849fe588b0e883bde69c89e69588e5ba94e5afb9e78eafe5a283e68c91e68898efbc8ce99c80e8a681e98082e5bd93e99abee5baa6e79a84e68c91e68898e4b88ee6b885e699b0e58f8de9a688efbc9b0a2d20e5bd92e5b19ee6849fefbc8872656c617465646e657373efbc89efbc9ae6849fe588b0e8a2abe585b3e5bf83e38081e5b19ee4ba8ee7bea4e4bd93e380820ae585b3e994aee78eb0e8b1a1efbc9a0a2d20e5beb7e8a5bfe69588e5ba94efbc886f7665726a757374696669636174696f6e20656666656374efbc89efbc9ae5afb9e58e9fe69cace58685e59ca8e6849fe585b4e8b6a3e79a84e6b4bbe58aa8e7bb99e4ba88e5a496e983a8e5a596e58ab1efbc88e5b0a4e585b6e9a284e69c9fe680a7e38081e68ea7e588b6e680a7e5a596e58ab1efbc89efbc8ce58685e59ca8e58aa8e69cbae58f8de8808ce4b88be9998de28094e28094e3808ce4b8bae992b1e794bbe794bbe3808de58f96e4bba3e3808ce4b8bae4b990e8b6a3e794bbe794bbe3808defbc9b0a2d20e5bf83e6b581efbc88e5a591e5858be6a3aee7b1b3e59388e8b596efbc89efbc9ae585a8e7a59ee8b4afe6b3a8e4ba8ee68c91e68898e4b88ee68a80e883bde58cb9e9858de79a84e6b4bbe58aa8e697b6e79a84e69c80e4bc98e4bd93e9aa8ce28094e28094e79baee6a087e6b885e699b0e38081e58db3e697b6e58f8de9a688e38081e8a18ce58aa8e4b88ee6848fe8af86e59088e4b880e38081e887aae68891e6848fe8af86e6b688e5a4b1efbc9be68a80e883bde9ab98e68c91e68898e4bd8ee28692e58e8ce580a6efbc8ce68a80e883bde4bd8ee68c91e68898e9ab98e28692e784a6e89991efbc9b0a2d20e887aae68891e69588e883bde6849fefbc88e78fade69d9ce68b89efbc89efbc9ae3808ce68891e883bde5819ae588b0e3808de79a84e4bfa1e5bfb5e69da5e887aae68890e8b4a5e7bb8fe9aa8ce38081e69bbfe4bba3e7bb8fe9aa8ce38081e8a880e8afade8afb4e69c8de38081e7949fe79086e78ab6e68081e59b9be6ba90efbc8ce698afe8a18ce4b8bae59d9ae68c81e79a84e69c80e5bcbae9a284e6b58be599a8e4b98be4b880e380820a0ae5ba94e794a8efbc9ae5ae89e68e92e4bbbbe58aa1e697b6e7bb99e887aae4b8bbe69d83efbc88e3808ce4bda0e58fafe4bba5e9808941e6889642e8b7afe5be84e3808defbc89efbc9be99abee5baa6e8aebee59ca8e3808ce8b7b3e4b880e8b7b3e5a49fe5be97e79d80e3808de58cbae997b4efbc9be794a8e4bfa1e681afe680a7e58f8de9a688efbc88e3808ce4bda0e79a84e696b9e6b395e694b9e8bf9be4ba8658e3808defbc89e69bbfe4bba3e68ea7e588b6e680a7e8af84e4bbb7efbc88e3808ce8bf99e6a0b7e5819ae6898de5afb9e3808defbc89efbc9be4bf9de68aa4e58685e59ca8e585b4e8b6a3e5858de58f97e8bf87e5baa6e5a496e983a8e5a596e683a9e4beb5e89a80e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae58aa8e69cbae8b4a8e9878fe58f96e586b3e4ba8ee99c80e6b182e6bba1e8b6b3e8808ce99d9ee5a596e683a9e5bcbae5baa6e28094e28094e5a496e983a8e68ea7e588b6e6849fe4beb5e89a80e887aae4b8bbe6849fefbc8ce68a8ae3808ce68891e683b3e5819ae3808de694b9e58699e4b8bae3808ce8a2abe8bfabe5819ae3808defbc8ce4b880e697a6e5a596e58ab1e6b688e5a4b1e8a18ce4b8bae58db3e6b688e5a4b1efbc9be5bf83e6b581e698afe68c91e688982de68a80e883bde58aa8e68081e5b9b3e8a1a1e4b88be79a84e6b3a8e6848fe58a9be5ae8ce585a8e694b6e6959be78ab6e68081efbc8c20696e7472696e7369632072657761726420e58db3e4bd93e9aa8ce69cace8baabe380820a', 'hex'),
    1842, 694,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_motivation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '2aa8c64e-e9cb-5584-a094-f9554ce6cd4c', '0e4c2614-5c94-5176-bdc9-6876a7900f1a', '3391e376-33d3-50d7-a1e6-bcc4670c987f', 'psych_philosophy', 0, '心理学·动机：自我决定理论与心流',
    NULL, NULL, 0, 576,
    '# 动机：自我决定理论与心流

德西与瑞安的自我决定理论（SDT）：人类动机是自主的连续体——外部调节→内摄调节（内疚/ pride 驱动）→认同调节→整合调节→内在动机（活动本身即奖励）。
三大基本心理需求（所有文化通用）：
- 自主感（autonomy）：行为出于自己的意志与价值，而非被胁迫——注意自主≠独立，也≠无结构；
- 胜任感（competence）：感到能有效应对环境挑战，需要适当难度的挑战与清晰反馈；
- 归属感（relatedness）：感到被关心、属于群体。
关键现象：
- 德西效应（overjustification effect）：对原本内在感兴趣的活动给予外部奖励（尤其预期性、控制性奖励），内在动机反而下降——「为钱画画」取代「为乐趣画画」；
- 心流（契克森米哈赖）：全神贯注于挑战与技能匹配的活动时的最优体验——目标清晰、即时反馈、行动与意识合一、自我意识消失；技能高挑战低→厌倦，技能低挑战高→焦虑；
- 自我效能感（班杜拉）：「我能做到」的信念来自成败经验、替代经验、言语说服、生理状态四源，是行为坚持的最强预测器之一。

应用：安排任务时给自主权（「你可以选A或B路径」）；难度设在「跳一跳够得着」区间；用信息性反馈（「你的方法改进了X」）替代控制性评价（「这样做才对」）；保护内在兴趣免受过度外部奖惩侵蚀。', '# 动机：自我决定理论与心流

德西与瑞安的自我决定理论（SDT）：人类动机是自主的连续体——外部调节→内摄调节（内疚/ pride 驱动）→认同调节→整合调节→内在动机（活动本身即奖励）。
三大基本心理需求（所有文化通用）：
- 自主感（autonomy）：行为出于自己的意志与价值，而非被胁迫——注意自主≠独立，也≠无结构；
- 胜任感（competence）：感到能有效应对环境挑战，需要适当难度的挑战与清晰反馈；
- 归属感（relatedness）：感到被关心、属于群体。
关键现象：
- 德西效应（overjustification effect）：对原本内在感兴趣的活动给予外部奖励（尤其预期性、控制性奖励），内在动机反而下降——「为钱画画」取代「为乐趣画画」；
- 心流（契克森米哈赖）：全神贯注于挑战与技能匹配的活动时的最优体验——目标清晰、即时反馈、行动与意识合一、自我意识消失；技能高挑战低→厌倦，技能低挑战高→焦虑；
- 自我效能感（班杜拉）：「我能做到」的信念来自成败经验、替代经验、言语说服、生理状态四源，是行为坚持的最强预测器之一。

应用：安排任务时给自主权（「你可以选A或B路径」）；难度设在「跳一跳够得着」区间；用信息性反馈（「你的方法改进了X」）替代控制性评价（「这样做才对」）；保护内在兴趣免受过度外部奖惩侵蚀。
动机 自我决定理论 内在动机 外在动机 心流 德西效应 自主 胜任 胜任感 归属感 flow Self-Determination Theory', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_motivation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '动机', '自我决定理论', '内在动机', '外在动机', '心流', '德西效应', '自主', '胜任']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '47e910cf-2fd0-5c5c-82a7-37b290c8d877', '0e4c2614-5c94-5176-bdc9-6876a7900f1a', '3391e376-33d3-50d7-a1e6-bcc4670c987f', 'psych_philosophy', 1, '原理',
    NULL, NULL, 578, 694,
    '## 原理

原理：动机质量取决于需求满足而非奖惩强度——外部控制感侵蚀自主感，把「我想做」改写为「被迫做」，一旦奖励消失行为即消失；心流是挑战-技能动态平衡下的注意力完全收敛状态， intrinsic reward 即体验本身。', '## 原理

原理：动机质量取决于需求满足而非奖惩强度——外部控制感侵蚀自主感，把「我想做」改写为「被迫做」，一旦奖励消失行为即消失；心流是挑战-技能动态平衡下的注意力完全收敛状态， intrinsic reward 即体验本身。
动机 自我决定理论 内在动机 外在动机 心流 德西效应 自主 胜任 胜任感 归属感 flow Self-Determination Theory', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_motivation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '动机', '自我决定理论', '内在动机', '外在动机', '心流', '德西效应', '自主', '胜任']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 人格心理学：大五特质与情境之争
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '3ed1ef6a-cee9-57d0-a50c-4f4d4c59120e', 'psych_philosophy', 'REFERENCE', '人格心理学：大五特质与情境之争', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    'd82bec2a694330efccde42e6512391577c0578ff67cfe53106bfd9339eb86e5d', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_personality',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["人格", "大五人格", "OCEAN", "外向性", "宜人性", "尽责性", "神经质", "开放性", "特质", "情境主义", "米歇尔", "Big Five"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_personality'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '5a3f215e-5bf7-5f62-8094-0225d0c32518', '3ed1ef6a-cee9-57d0-a50c-4f4d4c59120e', 'psych_philosophy', '人格心理学：大五特质与情境之争', 'psych_philosophy/psych_personality.md',
    'text/markdown', '.md', 'd82bec2a694330efccde42e6512391577c0578ff67cfe53106bfd9339eb86e5d', decode('2320e4babae6a0bce5bf83e79086e5ada6efbc9ae5a4a7e4ba94e789b9e8b4a8e4b88ee68385e5a283e4b98be4ba890a0ae5a4a7e4ba94e6a8a1e59e8befbc886c65786963616c206879706f74686573697320e8af8de6b187e5ada6e58187e8aebeefbc9ae4babae6a0bce9878de8a681e7bbb4e5baa6e6b289e6b780e59ca8e8afade8a880e4b8adefbc89efbc9a0a2d204f20e5bc80e694bee680a7efbc9ae683b3e8b1a1e38081e5aea1e7be8ee38081e6b182e5bc82e6b182e696b0efbc9be9ab98e58886e5a5bde5a587efbc8ce4bd8ee58886e5ae88e68890efbc9b0a2d204320e5b0bde8b4a3e680a7efbc9ae69da1e79086e38081e887aae5be8be38081e68890e5b0b1207374726976696e67efbc9be698afe5b7a5e4bd9ce7bba9e69588e4b88ee5afbfe591bde8be83e7a8b3e5ae9ae79a84e9a284e6b58be599a8efbc9b0a2d204520e5a496e59091e680a7efbc9ae7a7afe69e81e68385e7bbaae680a7e38081e7a4bee4baa4e38081e4b8bbe5bca0e680a7efbc9be6b3a8e6848fe3808ce5a496e59091e289a0e788b1e8afb4e8af9de3808defbc8ce58fafe68b86e4b8bae783ade683857673e4b8bbe5bca0e680a7efbc9b0a2d204120e5ae9ce4babae680a7efbc9ae4bfa1e4bbbbe38081e588a9e4bb96e38081e59088e4bd9ce580bee59091efbc9be9ab98e58886e59088e4bd9ce4bd86e69893e8a2abe588a9e794a8efbc9b0a2d204e20e7a59ee7bb8fe8b4a8efbc88e68385e7bbaae4b88de7a8b3e5ae9ae680a7efbc89efbc9ae8b49fe680a7e68385e7bbaae69893e6849fe5baa6efbc9be698afe68a91e98381e784a6e89991e79a84e9a38ee999a9e7bbb4e5baa6efbc8ce4b99fe698afe68385e7bbaae8b083e88a82e8aeade7bb83e79a84e99db6e782b9e380820ae8af81e68daee4b88ee4ba89e8aebaefbc9a0a2d20e789b9e8b4a8e6b58be8af952de9878de6b58be4bfa1e5baa6e4b8ade7ad89efbc88e7baa6302e38efbc89efbc8ce8b7a8e68385e5a283e4b880e887b4e680a7e4bd8ee4ba8ee79bb4e8a789e28094e28094e7b1b3e6ad87e5b094e68385e5a283e4b8bbe4b989efbc9ae8a18ce4b8bae58f97e68385e5a283e7babfe7b4a2e5bcbae8b083e588b6efbc8ce3808ce4babae6a0bce4b880e887b4e680a7e3808de983a8e58886e698afe68891e4bbace8a782e5af9fe88085e79a84e99499e8a789efbc9b0a2d20e58f8ce8b7afe5be84e695b4e59088efbc9ae88ba5e5bcbae68385e5a283efbc88e5869be9989fe38081e4bfaee98193e999a2efbc89e58e8be588b6e8a1a8e8bebeefbc8ce5bcb1e68385e5a283e9878ae694bee789b9e8b4a8efbc9be789b9e8b4a8e9a284e6b58be3808ce8b7a8e68385e5a283e5b9b3e59d87e3808de4b88ee3808ce995bfe69c9fe8819ae59088e8a18ce4b8bae3808de69c80e58786efbc9b0a2d20e58fafe5a191e680a7efbc9ae5a4a7e4ba94e789b9e8b4a8e99a8fe5b9b4e9be84e7b3bbe7bb9fe58f98e58c96efbc88e5b0bde8b4a3e680a7e4b88ee5ae9ce4babae680a7e99a8fe5b9b4e9be84e4b88ae58d87efbc8ce7a59ee7bb8fe8b4a8e4b88be9998de28094e28094e68890e7869fe6b395e58899efbc89efbc9be5bf83e79086e6b2bbe79697e4b88ee588bbe6848fe7bb83e4b9a0e58fafe7a7bbe58aa8e789b9e8b4a8e59d87e580bcefbc9b0a2d20e585a8e9878fe8a1a8e4b88ee7b1bbe59e8be8aebaefbc9a4d42544920e7ad89e7b1bbe59e8be68c87e6a087e4bfa1e69588e5baa6e4b88de8b6b3efbc8ce5ada6e69cafe7958ce4bba5e7bbb4e5baa6e8aea1e58886e4b8bae4b8bbe6b581e380820a0ae5ba94e794a8efbc9ae794a8e5a4a7e4ba94e68f8fe8bfb0e580bee59091e8808ce99d9ee8b4b4e6a087e7adbeefbc88e3808ce68891e59ca8e9998ce7949fe59cbae590884ee58d87e9ab98e3808defbc89efbc9be68ba9e581b62fe7bb84e9989fe79c8be789b9e8b4a8e79a84e4ba92e8a1a5e4b88ee79bb8e4bcbcefbc88e4bbb7e580bce8a782e79bb8e4bcbce38081e68a80e883bde4ba92e8a1a5e69bb4e7a8b3efbc89efbc9be694b9e58f98e4babae6a0bce79a84e58fafe8a18ce8b7afe5be84e698afe8a18ce4b8bae5ae9ee9aa8c2be78eafe5a283e8aebee8aea1efbc8ce8808ce99d9ee3808ce680a7e6a0bce58db3e591bde8bf90e3808de380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae789b9e8b4a8e698afe6bd9ce59ca8e580bee59091e79a84e6a682e78e87e58886e5b883efbc8ce4b88de698afe586b3e5ae9ae8aebae68c89e992aee28094e28094e8a18ce4b8baefbc9de789b9e8b4a8c397e68385e5a283c397e8aea4e79fa5e79a84e4baa4e4ba92e587bde695b0efbc9be8819ae59088e8a18ce4b8bae6af94e58d95e6aca1e8a18ce4b8bae69bb4e883bde68fade7a4bae789b9e8b4a8efbc9be4babae6a0bce59ca8e68890e5b9b4e697a9e69c9fe5908ee4bb8de7bc93e685a2e6bc82e7a7bbefbc8ce8afb4e6988ee585b6e698afe58aa8e68081e7b3bbe7bb9fe8808ce99d9ee59bbae5ae9ae7bb93e69e84e380820a', 'hex'),
    1853, 681,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_personality'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '5aab40a0-69bb-511c-9a0c-8e3bd56f4964', '5a3f215e-5bf7-5f62-8094-0225d0c32518', '3ed1ef6a-cee9-57d0-a50c-4f4d4c59120e', 'psych_philosophy', 0, '心理学·人格心理学：大五特质与情境之争',
    NULL, NULL, 0, 584,
    '# 人格心理学：大五特质与情境之争

大五模型（lexical hypothesis 词汇学假设：人格重要维度沉淀在语言中）：
- O 开放性：想象、审美、求异求新；高分好奇，低分守成；
- C 尽责性：条理、自律、成就 striving；是工作绩效与寿命较稳定的预测器；
- E 外向性：积极情绪性、社交、主张性；注意「外向≠爱说话」，可拆为热情vs主张性；
- A 宜人性：信任、利他、合作倾向；高分合作但易被利用；
- N 神经质（情绪不稳定性）：负性情绪易感度；是抑郁焦虑的风险维度，也是情绪调节训练的靶点。
证据与争论：
- 特质测试-重测信度中等（约0.8），跨情境一致性低于直觉——米歇尔情境主义：行为受情境线索强调制，「人格一致性」部分是我们观察者的错觉；
- 双路径整合：若强情境（军队、修道院）压制表达，弱情境释放特质；特质预测「跨情境平均」与「长期聚合行为」最准；
- 可塑性：大五特质随年龄系统变化（尽责性与宜人性随年龄上升，神经质下降——成熟法则）；心理治疗与刻意练习可移动特质均值；
- 全量表与类型论：MBTI 等类型指标信效度不足，学术界以维度计分为主流。

应用：用大五描述倾向而非贴标签（「我在陌生场合N升高」）；择偶/组队看特质的互补与相似（价值观相似、技能互补更稳）；改变人格的可行路径是行为实验+环境设计，而非「性格即命运」。', '# 人格心理学：大五特质与情境之争

大五模型（lexical hypothesis 词汇学假设：人格重要维度沉淀在语言中）：
- O 开放性：想象、审美、求异求新；高分好奇，低分守成；
- C 尽责性：条理、自律、成就 striving；是工作绩效与寿命较稳定的预测器；
- E 外向性：积极情绪性、社交、主张性；注意「外向≠爱说话」，可拆为热情vs主张性；
- A 宜人性：信任、利他、合作倾向；高分合作但易被利用；
- N 神经质（情绪不稳定性）：负性情绪易感度；是抑郁焦虑的风险维度，也是情绪调节训练的靶点。
证据与争论：
- 特质测试-重测信度中等（约0.8），跨情境一致性低于直觉——米歇尔情境主义：行为受情境线索强调制，「人格一致性」部分是我们观察者的错觉；
- 双路径整合：若强情境（军队、修道院）压制表达，弱情境释放特质；特质预测「跨情境平均」与「长期聚合行为」最准；
- 可塑性：大五特质随年龄系统变化（尽责性与宜人性随年龄上升，神经质下降——成熟法则）；心理治疗与刻意练习可移动特质均值；
- 全量表与类型论：MBTI 等类型指标信效度不足，学术界以维度计分为主流。

应用：用大五描述倾向而非贴标签（「我在陌生场合N升高」）；择偶/组队看特质的互补与相似（价值观相似、技能互补更稳）；改变人格的可行路径是行为实验+环境设计，而非「性格即命运」。
人格 大五人格 OCEAN 外向性 宜人性 尽责性 神经质 开放性 特质 情境主义 米歇尔 Big Five', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_personality',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '人格', '大五人格', 'OCEAN', '外向性', '宜人性', '尽责性', '神经质', '开放性']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '2b363b8e-4346-5395-aa28-54a3a2b717af', '5a3f215e-5bf7-5f62-8094-0225d0c32518', '3ed1ef6a-cee9-57d0-a50c-4f4d4c59120e', 'psych_philosophy', 1, '原理',
    NULL, NULL, 586, 681,
    '## 原理

原理：特质是潜在倾向的概率分布，不是决定论按钮——行为＝特质×情境×认知的交互函数；聚合行为比单次行为更能揭示特质；人格在成年早期后仍缓慢漂移，说明其是动态系统而非固定结构。', '## 原理

原理：特质是潜在倾向的概率分布，不是决定论按钮——行为＝特质×情境×认知的交互函数；聚合行为比单次行为更能揭示特质；人格在成年早期后仍缓慢漂移，说明其是动态系统而非固定结构。
人格 大五人格 OCEAN 外向性 宜人性 尽责性 神经质 开放性 特质 情境主义 米歇尔 Big Five', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_personality',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '人格', '大五人格', 'OCEAN', '外向性', '宜人性', '尽责性', '神经质', '开放性']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 依恋理论：从婴儿陌生情境到成人亲密关系
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'a75b7a44-cf2f-5ae8-82dd-3a70dab1e736', 'psych_philosophy', 'REFERENCE', '依恋理论：从婴儿陌生情境到成人亲密关系', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    '8cf5b4a99d2bc1974eb812be8c184ecbc321388c5410b58948e89f86fda3842b', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attachment',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["依恋", "鲍尔比", "安斯沃斯", "陌生情境", "安全型", "焦虑型", "回避型", "混乱型", "内部工作模型", "attachment", "Bowlby"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_attachment'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '64aa029b-0d40-5fd8-9c1a-c74329285c49', 'a75b7a44-cf2f-5ae8-82dd-3a70dab1e736', 'psych_philosophy', '依恋理论：从婴儿陌生情境到成人亲密关系', 'psych_philosophy/psych_attachment.md',
    'text/markdown', '.md', '8cf5b4a99d2bc1974eb812be8c184ecbc321388c5410b58948e89f86fda3842b', decode('2320e4be9de6818be79086e8aebaefbc9ae4bb8ee5a9b4e584bfe9998ce7949fe68385e5a283e588b0e68890e4babae4bab2e5af86e585b3e7b3bb0a0ae9b28de5b094e6af94e4be9de6818be79086e8aebaefbc9ae5a9b4e584bfe4b88ee785a7e68aa4e88085e5bda2e68890e68385e6849fe7babde5b8a6efbc8ce79baee79a84e698afe7949fe5ad982070726f78696d697479efbc8870726f78696d697479207365656b696e67efbc89e28094e28094e4be9de6818be7b3bbe7bb9fe4bba5e3808ce4bab2e8bf91e5ae89e585a8e5afb9e8b1a1e3808de4b8bae7acace4b880e7ad96e795a5efbc8ce58886e7a6bbe8a7a6e58f91e68a97e8aeaeefbc88e593ade5968ae5afbbe689beefbc89e28692e7bb9de69c9be28692e68a91e983812fe590a6e8aea4e4b889e998b6e6aeb5e380820ae5ae89e696afe6b283e696afe9998ce7949fe68385e5a283e5ae9ee9aa8cefbc883131e4b8aae69c88e9be84efbc89e58886e7b1bbefbc9a0a2d20e5ae89e585a8e59e8befbc88e7baa6363525efbc89efbc9ae785a7e68aa4e88085e7a6bbe5bc80e697b6e4b88de5ae89e38081e59b9ee69da5e697b6e4b8bbe58aa8e5afbbe6b182e68ea5e8a7a6e5b9b6e8bf85e9809fe8a2abe5ae89e68a9aefbc9be68ea2e7b4a2e8a18ce4b8bae4bba5e785a7e68aa4e88085e4b8bae5ae89e585a8e59fbae59cb0efbc9b0a2d20e784a6e899912de79f9be79bbee59e8befbc88e7baa6313525efbc89efbc9ae9878de8819ae697b6e697a2e5afbbe6b182e68ea5e8a7a6e58f88e58f8de68a97efbc88e68ea8e5bc80e58f88e7b298e79d80efbc89efbc8ce99abee8a2abe5ae89e68a9aefbc9b0a2d20e59b9ee981bfe59e8befbc88e7baa6323025efbc89efbc9ae9878de8819ae697b6e59b9ee981bfe38081e5bfbde8a786e785a7e68aa4e88085efbc8ce7949fe79086e4b88ae58db4e5908ce6a0b7e5ba94e6bf80efbc88e79aaee8b4a8e98687e58d87e9ab98e28094e28094e3808ce8a1a8e99da2e5b9b3e99d99e3808de68ea9e79b96e9ab98e594a4e98692efbc89efbc9b0a2d20e6b7b7e4b9b1e59e8befbc883c313025efbc89efbc9ae79f9be79bbee38081e586bbe7bb93e38081e588bbe69dbfe58aa8e4bd9ce28094e28094e785a7e68aa4e88085e5908ce697b6e698afe68190e683a7e69da5e6ba90efbc8ce697a0e7ad96e795a5e58fafe794a8e380820ae5bda2e68890e69cbae588b6efbc9ae785a7e68aa4e88085e5afb9e5a9b4e584bfe4bfa1e58fb7e79a84e59b9ee5ba94e4b880e887b4e680a7efbc88e8808ce99d9ee5ae8ce7be8eefbc89e5a191e980a0e3808ce58685e983a8e5b7a5e4bd9ce6a8a1e59e8be3808defbc88696e7465726e616c20776f726b696e67206d6f64656cefbc89efbc9ae4bb96e4babae58fafe99da0e59097efbc9fe68891e580bce5be97e8a2abe785a7e9a1bee59097efbc9f0ae68890e4babae698a0e5b084efbc8848617a616e202620536861766572efbc9b4d61696e2d476f6c6477796e20e68890e4babae4be9de6818be8aebfe8b088414149efbc89efbc9ae5ae89e585a8e59e8befbc9de88892e98082e4bab2e5af86e4b88ee78bace7ab8befbc9be784a6e89991e59e8befbc9de8bf87e5baa6e99c80e8a681e7a1aee8aea4e38081e68095e8a2abe68a9be5bc83e38081e8bfbde98090efbc9be59b9ee981bfe59e8befbc9de58e8be68a91e4be9de6818be99c80e6b182e38081e8bf87e5baa6e887aae8b6b3e38081e98083e981bfefbc9be6b7b7e4b9b12fe68190e683a7e59e8befbc9de683b3e99da0e8bf91e58f88e68190e683a7e380820a206561726e6564207365637572697479efbc88e4b9a0e5be97e680a7e5ae89e585a8efbc89efbc9ae4ba8be5908ee58f99e8bfb0e79a84e8bf9ee8b4afe680a7e4b88ee6849fe6bf80e7a88be5baa6e6af94e7aba5e5b9b4e4ba8be4bbb6e69cace8baabe69bb4e883bde9a284e6b58be68890e5b9b4e4be9de6818be5ae89e585a8e28094e28094e9878de58699e58f99e4ba8be58fafe694b9e58f98e4be9de6818be4bd8de7bdaee380820a0ae5ba94e794a8efbc9ae8af86e588abe887aae5b7b1e59ca8e586b2e7aa81e4b8ade79a84e4be9de6818be7ad96e795a5efbc88e8bfbd2de98083e5beaae78eafefbc9ae784a6e89991e59e8be8bfbde38081e59b9ee981bfe59e8be98083efbc8ce4ba92e79bb8e6bf80e6b4bbe5afb9e696b9e69c80e59d8fe99da2efbc89efbc9be794a8e3808ce68891e99c80e8a68158e3808de79a84e79bb4e68ea5e8afb7e6b182e69bbfe4bba3e8af95e68ea2efbc9be5ae89e585a8e8a18ce4b8bae58fafe7bb83e4b9a0e28094e28094e5bbb6e8bf9fe58f8de5ba94e38081e591bde5908de99c80e6b182e38081e4bfaee5a48de5b09de8af95e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae697a9e69c9fe585b3e7b3bbe7bb8fe9aa8ce8a2abe58685e58c96e4b8bae585b3e4ba8ee887aae68891e4b88ee4bb96e4babae79a84e9a284e6b58be680a7e6a8a1e59e8befbc8ce887aae58aa8e6b39be58c96e588b0e5908ee7bbade585b3e7b3bbefbc88e6a8a1e59e8be698afe9a284e6b58be69cbae599a8efbc8ce4b88de698afe591bde8bf90efbc89efbc9be4be9de6818be5ae89e585a8e6849fe79a84e7949fe79086e59fbae7a180e698afe3808ce58e8be58a9be697b6e69c89e4babae58fafe8bf91e3808de79a84e8b083e88a82e59b9ee8b7afefbc9be68890e5b9b4e7bb8fe9aa8ce4b88ee696b0e585b3e7b3bbe58fafe4bfaee8aea2e6a8a1e59e8befbc88e7a59ee7bb8fe58fafe5a191e680a72be4bfaee6ada3e680a7e68385e6849fe7bb8fe9aa8cefbc89efbc8ce69585e4be9de6818be7b1bbe59e8be58fafe8bf81e7a7bbe380820a', 'hex'),
    2102, 798,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attachment'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'a3a5f299-1b21-51e9-adf4-26b959c6f839', '64aa029b-0d40-5fd8-9c1a-c74329285c49', 'a75b7a44-cf2f-5ae8-82dd-3a70dab1e736', 'psych_philosophy', 0, '心理学·依恋理论：从婴儿陌生情境到成人亲密关系',
    NULL, NULL, 0, 673,
    '# 依恋理论：从婴儿陌生情境到成人亲密关系

鲍尔比依恋理论：婴儿与照护者形成情感纽带，目的是生存 proximity（proximity seeking）——依恋系统以「亲近安全对象」为第一策略，分离触发抗议（哭喊寻找）→绝望→抑郁/否认三阶段。
安斯沃斯陌生情境实验（11个月龄）分类：
- 安全型（约65%）：照护者离开时不安、回来时主动寻求接触并迅速被安抚；探索行为以照护者为安全基地；
- 焦虑-矛盾型（约15%）：重聚时既寻求接触又反抗（推开又粘着），难被安抚；
- 回避型（约20%）：重聚时回避、忽视照护者，生理上却同样应激（皮质醇升高——「表面平静」掩盖高唤醒）；
- 混乱型（<10%）：矛盾、冻结、刻板动作——照护者同时是恐惧来源，无策略可用。
形成机制：照护者对婴儿信号的回应一致性（而非完美）塑造「内部工作模型」（internal working model）：他人可靠吗？我值得被照顾吗？
成人映射（Hazan & Shaver；Main-Goldwyn 成人依恋访谈AAI）：安全型＝舒适亲密与独立；焦虑型＝过度需要确认、怕被抛弃、追逐；回避型＝压抑依恋需求、过度自足、逃避；混乱/恐惧型＝想靠近又恐惧。
 earned security（习得性安全）：事后叙述的连贯性与感激程度比童年事件本身更能预测成年依恋安全——重写叙事可改变依恋位置。

应用：识别自己在冲突中的依恋策略（追-逃循环：焦虑型追、回避型逃，互相激活对方最坏面）；用「我需要X」的直接请求替代试探；安全行为可练习——延迟反应、命名需求、修复尝试。', '# 依恋理论：从婴儿陌生情境到成人亲密关系

鲍尔比依恋理论：婴儿与照护者形成情感纽带，目的是生存 proximity（proximity seeking）——依恋系统以「亲近安全对象」为第一策略，分离触发抗议（哭喊寻找）→绝望→抑郁/否认三阶段。
安斯沃斯陌生情境实验（11个月龄）分类：
- 安全型（约65%）：照护者离开时不安、回来时主动寻求接触并迅速被安抚；探索行为以照护者为安全基地；
- 焦虑-矛盾型（约15%）：重聚时既寻求接触又反抗（推开又粘着），难被安抚；
- 回避型（约20%）：重聚时回避、忽视照护者，生理上却同样应激（皮质醇升高——「表面平静」掩盖高唤醒）；
- 混乱型（<10%）：矛盾、冻结、刻板动作——照护者同时是恐惧来源，无策略可用。
形成机制：照护者对婴儿信号的回应一致性（而非完美）塑造「内部工作模型」（internal working model）：他人可靠吗？我值得被照顾吗？
成人映射（Hazan & Shaver；Main-Goldwyn 成人依恋访谈AAI）：安全型＝舒适亲密与独立；焦虑型＝过度需要确认、怕被抛弃、追逐；回避型＝压抑依恋需求、过度自足、逃避；混乱/恐惧型＝想靠近又恐惧。
 earned security（习得性安全）：事后叙述的连贯性与感激程度比童年事件本身更能预测成年依恋安全——重写叙事可改变依恋位置。

应用：识别自己在冲突中的依恋策略（追-逃循环：焦虑型追、回避型逃，互相激活对方最坏面）；用「我需要X」的直接请求替代试探；安全行为可练习——延迟反应、命名需求、修复尝试。
依恋 鲍尔比 安斯沃斯 陌生情境 安全型 焦虑型 回避型 混乱型 内部工作模型 attachment Bowlby', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attachment',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '依恋', '鲍尔比', '安斯沃斯', '陌生情境', '安全型', '焦虑型', '回避型', '混乱型']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'a19bcacc-7164-5003-a27c-93a59f2ad33c', '64aa029b-0d40-5fd8-9c1a-c74329285c49', 'a75b7a44-cf2f-5ae8-82dd-3a70dab1e736', 'psych_philosophy', 1, '原理',
    NULL, NULL, 675, 798,
    '## 原理

原理：早期关系经验被内化为关于自我与他人的预测性模型，自动泛化到后续关系（模型是预测机器，不是命运）；依恋安全感的生理基础是「压力时有人可近」的调节回路；成年经验与新关系可修订模型（神经可塑性+修正性情感经验），故依恋类型可迁移。', '## 原理

原理：早期关系经验被内化为关于自我与他人的预测性模型，自动泛化到后续关系（模型是预测机器，不是命运）；依恋安全感的生理基础是「压力时有人可近」的调节回路；成年经验与新关系可修订模型（神经可塑性+修正性情感经验），故依恋类型可迁移。
依恋 鲍尔比 安斯沃斯 陌生情境 安全型 焦虑型 回避型 混乱型 内部工作模型 attachment Bowlby', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attachment',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '依恋', '鲍尔比', '安斯沃斯', '陌生情境', '安全型', '焦虑型', '回避型', '混乱型']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 认知失调与自我辩护
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'c5c45f0d-0004-5511-8039-830bb674119e', 'psych_philosophy', 'REFERENCE', '认知失调与自我辩护', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    '28688611bc222dba72dd38e6d1bcb62773db3da0f130fdce16a72c0538d5c6d9', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_dissonance',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["认知失调", "费斯汀格", "自我辩护", "合理化", "不充分理由", "登门槛", "承诺一致", "cognitive dissonance"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_dissonance'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '974591f1-6169-550f-a950-0ef0c627d65a', 'c5c45f0d-0004-5511-8039-830bb674119e', 'psych_philosophy', '认知失调与自我辩护', 'psych_philosophy/psych_dissonance.md',
    'text/markdown', '.md', '28688611bc222dba72dd38e6d1bcb62773db3da0f130fdce16a72c0538d5c6d9', decode('2320e8aea4e79fa5e5a4b1e8b083e4b88ee887aae68891e8bea9e68aa40a0ae8b4b9e696afe6b180e6a0bcefbc8831393537efbc89efbc9ae4babae68c81e69c89e4ba92e79bb8e79f9be79bbee79a84e8aea4e79fa5efbc88e4bfa1e5bfb5e38081e68081e5baa6e38081e8a18ce4b8baefbc89e697b6e4baa7e7949fe4b88de98082efbc88e5a4b1e8b083efbc89efbc8ce58aa8e69cbae680a7e59cb0e9998de4bd8ee5a4b1e8b083e28094e28094e9809ae5b8b8e9809ae8bf87e694b9e58f98e68081e5baa6e8808ce99d9ee694b9e58f98e8a18ce4b8baefbc88e8a18ce4b8bae5b7b2e58f91e7949fefbc89e380820ae7bb8fe585b8e5ae9ee9aa8cefbc9a0a2d2031e7be8ee585832f3230e7be8ee58583e5bcbae8a18ce8afb4e8b08ee5ae9ee9aa8cefbc8846657374696e6765722026204361726c736d697468efbc89efbc9ae8aea9e8a2abe8af95e59091e4b88be4b880e4babae8b08ee7a7b0e697a0e8818ae4bbbbe58aa1e69c89e8b6a3e38082e7bb993230e7be8ee58583efbc88e79086e794b1e58585e58886efbc89e88085e68081e5baa6e4b88de58f98efbc9be7bb9931e7be8ee58583efbc88e79086e794b1e4b88de58585e58886efbc89e88085e58f8de8808c20726174696e677320e4bbbbe58aa1e69bb4e69c89e8b6a3e28094e28094e3808ce68891e6b2a1e69c89e5a5bde79086e794b1e58db4e8afb4e8b08eefbc8ce4b880e5ae9ae698afe59ba0e4b8bae68891e8a789e5be97e5ae83e69c89e8b6a3e3808defbc9b0a2d20e887aae794b1e98089e68ba9e88c83e5bc8fefbc9ae586b3e7ad96e5908ee9ab98e8b083e5b7b2e98089e9a1b9e38081e4bd8ee8b4ace69caae98089e9a1b9efbc88706f73742d6465636973696f6e20646973736f6e616e6365efbc8ce4b9b0e5ae8ce5b0b1e5a4b8efbc89efbc9b0a2d20e58aaae58a9be8bea9e68aa4efbc9ae8bf9be585a5e997a8e6a79be8b68ae9ab98efbc88e8b68ae59bb0e99abee38081e8b68ae4bb98e587baefbc89efbc8ce5afb9e7bb93e69e9ce8af84e4bbb7e8b68ae9ab98efbc88e585a5e4bc9ae4bbaae5bc8fe38081e6b289e6b2a1e68890e69cacefbc89efbc9b0a2d20e8a18ce4b8bae58588e4ba8ee68081e5baa6efbc9ae689bfe8afbae4b88ee4b880e887b4e680a7e58e8be58a9befbc88e7a4bee4bc9ae5bf83e79086e5ada6204369616c64696e69efbc89e28094e28094e5b08fe8afb7e6b182e8a2abe68ea5e58f97e5908eefbc8ce69bb4e5a4a7e5908ce7b1bbe8afb7e6b182e69bb4e69893e8a2abe68ea5e58f97efbc88e799bbe997a8e6a79be68a80e69cafefbc89e380820ae5878fe5b091e5a4b1e8b083e79a84e5b8b8e794a8e8b7afe5be84efbc9ae694b9e58f98e8a18ce4b8bae38081e5a29ee58aa0e696b0e8aea4e79fa5efbc88e3808ce4bd86e698afe280a6e280a6e3808defbc89e38081e9998de4bd8ee8aea4e79fa5e9878de8a681e680a7efbc88e3808ce697a0e68980e8b093e595a6e3808defbc89e38081e59088e79086e58c96e380820a0ae5ba94e794a8efbc9ae683b3e694b9e58f98e69f90e4babaefbc88e68896e887aae5b7b1efbc89e79a84e68081e5baa6efbc8ce58588e68ea8e58aa8e585b6e5819ae587bae585ace5bc80e79a84e5b08fe689bfe8afba2fe5b08fe8a18ce4b8baefbc9be887aae5b7b1e5bcbae78388e7bbb4e68aa4e4b880e4b8aae8a782e782b9e697b6efbc8ce8ada6e68395e698afe590a6e59ca8e8bea9e68aa4e8a18ce4b8bae8808ce99d9ee99988e8bfb0e4ba8be5ae9eefbc9be6b289e6b2a1e68890e69cace4b88de698afe79086e794b1e28094e28094e6848fe8af86e588b0e3808ce58aaae58a9be8bea9e68aa4e3808de6ada3e59ca8e8bf90e4bd9ce58db3e58fafe8a7a3e999a4e585b6e9ad94e58a9be380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae4babae7bbb4e68aa4e79a84e4b88de698afe58786e7a1aee8808ce698afe3808ce8bf9ee8b4afe4b894e889afe5a5bde79a84e887aae68891e5bda2e8b1a1e3808defbc9be5a4b1e8b083e4bfa1e58fb7e794b1e8a18ce4b8bae4b88ee887aae68891e6a682e5bfb5e79a84e586b2e7aa81e8a7a6e58f91efbc8ce59ba0e6ada4e694b9e58f98e5b7b2e58f91e7949fe79a84e8a18ce4b8bae69c80e79c81e58a9be79a84e8b7afe5be84e698afe694b9e58699e68081e5baa6efbc9be4b88de58585e58886e79086e794b1efbc886c657373207468616e2073756666696369656e74206a757374696669636174696f6eefbc89e697b6e68081e5baa6e694b9e58f98e69c80e5a4a7e28094e28094e5a496e983a8e79086e794b1e8b68ae5bcb1efbc8ce58685e983a8e68081e5baa6e8b68ae99c80e8a681e9878de69e84e380820a', 'hex'),
    1736, 670,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_dissonance'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'd2dea73c-f579-5bbc-8b7d-1437566e62df', '974591f1-6169-550f-a950-0ef0c627d65a', 'c5c45f0d-0004-5511-8039-830bb674119e', 'psych_philosophy', 0, '心理学·认知失调与自我辩护',
    NULL, NULL, 0, 527,
    '# 认知失调与自我辩护

费斯汀格（1957）：人持有互相矛盾的认知（信念、态度、行为）时产生不适（失调），动机性地降低失调——通常通过改变态度而非改变行为（行为已发生）。
经典实验：
- 1美元/20美元强行说谎实验（Festinger & Carlsmith）：让被试向下一人谎称无聊任务有趣。给20美元（理由充分）者态度不变；给1美元（理由不充分）者反而 ratings 任务更有趣——「我没有好理由却说谎，一定是因为我觉得它有趣」；
- 自由选择范式：决策后高调已选项、低贬未选项（post-decision dissonance，买完就夸）；
- 努力辩护：进入门槛越高（越困难、越付出），对结果评价越高（入会仪式、沉没成本）；
- 行为先于态度：承诺与一致性压力（社会心理学 Cialdini）——小请求被接受后，更大同类请求更易被接受（登门槛技术）。
减少失调的常用路径：改变行为、增加新认知（「但是……」）、降低认知重要性（「无所谓啦」）、合理化。

应用：想改变某人（或自己）的态度，先推动其做出公开的小承诺/小行为；自己强烈维护一个观点时，警惕是否在辩护行为而非陈述事实；沉没成本不是理由——意识到「努力辩护」正在运作即可解除其魔力。', '# 认知失调与自我辩护

费斯汀格（1957）：人持有互相矛盾的认知（信念、态度、行为）时产生不适（失调），动机性地降低失调——通常通过改变态度而非改变行为（行为已发生）。
经典实验：
- 1美元/20美元强行说谎实验（Festinger & Carlsmith）：让被试向下一人谎称无聊任务有趣。给20美元（理由充分）者态度不变；给1美元（理由不充分）者反而 ratings 任务更有趣——「我没有好理由却说谎，一定是因为我觉得它有趣」；
- 自由选择范式：决策后高调已选项、低贬未选项（post-decision dissonance，买完就夸）；
- 努力辩护：进入门槛越高（越困难、越付出），对结果评价越高（入会仪式、沉没成本）；
- 行为先于态度：承诺与一致性压力（社会心理学 Cialdini）——小请求被接受后，更大同类请求更易被接受（登门槛技术）。
减少失调的常用路径：改变行为、增加新认知（「但是……」）、降低认知重要性（「无所谓啦」）、合理化。

应用：想改变某人（或自己）的态度，先推动其做出公开的小承诺/小行为；自己强烈维护一个观点时，警惕是否在辩护行为而非陈述事实；沉没成本不是理由——意识到「努力辩护」正在运作即可解除其魔力。
认知失调 费斯汀格 自我辩护 合理化 不充分理由 登门槛 承诺一致 cognitive dissonance', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_dissonance',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '认知失调', '费斯汀格', '自我辩护', '合理化', '不充分理由', '登门槛', '承诺一致', 'cognitive dissonance']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b29f29de-16c2-510f-b052-4c75e8822ebd', '974591f1-6169-550f-a950-0ef0c627d65a', 'c5c45f0d-0004-5511-8039-830bb674119e', 'psych_philosophy', 1, '原理',
    NULL, NULL, 529, 670,
    '## 原理

原理：人维护的不是准确而是「连贯且良好的自我形象」；失调信号由行为与自我概念的冲突触发，因此改变已发生的行为最省力的路径是改写态度；不充分理由（less than sufficient justification）时态度改变最大——外部理由越弱，内部态度越需要重构。', '## 原理

原理：人维护的不是准确而是「连贯且良好的自我形象」；失调信号由行为与自我概念的冲突触发，因此改变已发生的行为最省力的路径是改写态度；不充分理由（less than sufficient justification）时态度改变最大——外部理由越弱，内部态度越需要重构。
认知失调 费斯汀格 自我辩护 合理化 不充分理由 登门槛 承诺一致 cognitive dissonance', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_dissonance',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '认知失调', '费斯汀格', '自我辩护', '合理化', '不充分理由', '登门槛', '承诺一致', 'cognitive dissonance']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 心理学 · 归因错误：基本归因错误与行动者-观察者不对称
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '8c596ef7-263c-5633-9fa0-bb446d113a79', 'psych_philosophy', 'REFERENCE', '归因错误：基本归因错误与行动者-观察者不对称', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "psychology", "category_label": "心理学"}'::jsonb,
    'dd16152f49984b4dd74326b88047d3f31f57dc804c8ed10acb0dd30ff992d22d', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attribution',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "psychology", "category_label": "心理学", "keywords": ["归因", "基本归因错误", "行动者观察者", "自利偏差", "海德的归因理论", "权重影响函数", "attribution", "fundamental attribution error"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::psych_attribution'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'a1c86776-3736-577e-80cb-3c5d14bcafcf', '8c596ef7-263c-5633-9fa0-bb446d113a79', 'psych_philosophy', '归因错误：基本归因错误与行动者-观察者不对称', 'psych_philosophy/psych_attribution.md',
    'text/markdown', '.md', 'dd16152f49984b4dd74326b88047d3f31f57dc804c8ed10acb0dd30ff992d22d', decode('2320e5bd92e59ba0e99499e8afafefbc9ae59fbae69cace5bd92e59ba0e99499e8afafe4b88ee8a18ce58aa8e880852de8a782e5af9fe88085e4b88de5afb9e7a7b00a0ae6b5b7e5beb7efbc8831393538efbc89e5bc80e5889be5bd92e59ba0e79086e8aebaefbc9ae4babae5838fe3808ce69cb4e7b4a0e5bf83e79086e5ada6e5aeb6e3808defbc8ce4b8bae8a18ce4b8bae5afbbe689bee58e9fe59ba0efbc8ce6b2bfe4b889e4b8aae7bbb4e5baa6efbc9ae58685e983a87673e5a496e983a8e38081e7a8b3e5ae9a7673e4b88de7a8b3e5ae9ae38081e58fafe68ea77673e4b88de58fafe68ea7e380820ae587afe588a9e4b889e7bbb4e58d8fe58f98e79086e8aebaefbc88e585b1e58f98e6a8a1e59e8befbc89efbc9ae4bfa1e681afe58585e58886e697b6efbc8ce4babae794a8e58cbae588abe680a7efbc88e4bb96e4b99fe5afb9e588abe79a84e9a1b9e79baee8bf99e6a0b7efbc9fefbc89e38081e4b880e887b4e680a7efbc88e680bbe698afe8bf99e6a0b7efbc9fefbc89e38081e4b880e8b4afe680a7efbc88e8b7a8e697b6e997b4e680bbe698afefbc9fefbc89e5819ae5bd92e59ba0e380820ae7b3bbe7bb9fe680a7e99499e8afafefbc9a0a2d20e59fbae69cace5bd92e59ba0e99499e8afafefbc88526f73732031393737efbc89efbc9ae8a7a3e9878ae4bb96e4babae8a18ce4b8bae697b6e9ab98e4bcb0e4b8aae4babae789b9e8b4a8e38081e4bd8ee4bcb0e68385e5a283efbc88e3808ce4bb96e8bf9fe588b0e59ba0e4b8bae4bb96e68792e3808defbc89efbc9be8a7a3e9878ae887aae5b7b1e697b6e58f8de4b98befbc88e3808ce68891e8bf9fe588b0e59ba0e4b8bae5a0b5e8bda6e3808defbc89e28094e28094e983a8e58886e59ba0e4b8bae8a782e5af9fe784a6e782b9e5b7aee5bc82efbc88e79c8be4bb96e4babae697b6e4babae698afe784a6e782b9efbc8ce79c8be887aae5b7b1e697b6e78eafe5a283e698afe8838ce699afefbc89efbc9b0a2d20e8a18ce58aa8e880852de8a782e5af9fe88085e4b88de5afb9e7a7b0efbc9a204a6f6e65732026204e69736265747420e8b7a8e69687e58c96e9aa8ce8af81efbc88e590abe4b89ce4ba9ae69687e58c96efbc8ce7a88be5baa6e795a5e8bdbbe4bd86e5ad98e59ca8efbc89efbc9b0a2d20e887aae588a9e5818fe5b7aeefbc8873656c662d73657276696e672062696173efbc89efbc9ae68890e58a9fe5bd92e5b7b1efbc88e883bde58a9b2fe58aaae58a9befbc89efbc8ce5a4b1e8b4a5e5bd92e5a496efbc88e8bf90e6b0942fe4bbbbe58aa1e99abee5baa6efbc89e28094e28094e4bf9de68aa4e887aae5b08ae4bd86e998bbe7a28de5ada6e4b9a0efbc9b0a2d20e8a18ce4b8bae880852de8a782e5af9fe88085e4b98be5a496efbc9ae585b3e7b3bbe5bd92e59ba0e4b8ade79a84e3808ce6b688e69e81e6af94e8be83e99499e8a789e3808de38081e8b4ace68d9fe58f97e5aeb3e88085efbc886a7573742d776f726c64206879706f74686573697320e585ace6ada3e4b896e7958ce58187e8aebeefbc9ae58f97e5aeb3e88085e6b4bbe8afa5e28094e28094e7bbb4e68aa4e3808ce4b896e7958ce585ace5b9b3e3808de4bfa1e5bfb5e4bba5e6b182e5bf83e79086e5ae89e585a8efbc89e380820a0ae5ba94e794a8efbc9ae8a7a3e8afbbe4bb96e4babae8b49fe99da2e8a18ce4b8bae5898de5bcbae588b6e7949fe68890e887b3e5b091e4b8a4e4b8aae68385e5a283e58187e8aebeefbc88e4bb96e4bb8ae5a4a9e7bb8fe58e86e4ba86e4bb80e4b988efbc9fefbc89efbc9be5a48de79b98e5a4b1e8b4a5e58588e58897e58fafe68ea7e59ba0e7b4a0e5868de58897e5a496e983a8e59ba0e7b4a0efbc9be8ada6e68395e585ace6ada3e4b896e7958ce58187e8aebee28094e28094e3808ce4bb96e683a8e698afe59ba0e4b8bae4bb96e4b88de5a49fe58aaae58a9be3808de5b8b8e698afe887aae68891e998b2e5bea1e8808ce99d9ee58886e69e90e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae5bd92e59ba0e69c8de58aa1e4ba8ee4b8a4e4b8aae79baee6a087e28094e28094e8a7a3e9878ae4b896e7958cefbc88e68ea7e588b6e6849fefbc89e4b88ee7aea1e79086e887aae68891efbc88e887aae5b08a2fe5bd92e5b19eefbc89efbc9be79fa5e8a7892073616c69656e6365efbc88e784a6e782b9e69588e5ba94efbc89e4b88ee58aa8e69cbae680a7e68ea8e79086e58f8ce9878de5818fe7bdaeefbc8ce4bdbfe3808ce4baba3de58e9fe59ba0e3808de68890e4b8bae9bb98e8aea420686575726973746963efbc9be6a0a1e6ada3e99da0e7bb93e69e84e58c96e68f90e997aeefbc88e68385e5a283e6b885e58d95e38081e5a49ae7bbb4e5bd92e59ba0efbc89efbc8ce8808ce99d9ee6848fe5bf97e58a9be380820a', 'hex'),
    1776, 678,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attribution'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '6f7bd28a-6cb6-55ae-867e-6c4b6240b26e', 'a1c86776-3736-577e-80cb-3c5d14bcafcf', '8c596ef7-263c-5633-9fa0-bb446d113a79', 'psych_philosophy', 0, '心理学·归因错误：基本归因错误与行动者-观察者不对称',
    NULL, NULL, 0, 556,
    '# 归因错误：基本归因错误与行动者-观察者不对称

海德（1958）开创归因理论：人像「朴素心理学家」，为行为寻找原因，沿三个维度：内部vs外部、稳定vs不稳定、可控vs不可控。
凯利三维协变理论（共变模型）：信息充分时，人用区别性（他也对别的项目这样？）、一致性（总是这样？）、一贯性（跨时间总是？）做归因。
系统性错误：
- 基本归因错误（Ross 1977）：解释他人行为时高估个人特质、低估情境（「他迟到因为他懒」）；解释自己时反之（「我迟到因为堵车」）——部分因为观察焦点差异（看他人时人是焦点，看自己时环境是背景）；
- 行动者-观察者不对称： Jones & Nisbett 跨文化验证（含东亚文化，程度略轻但存在）；
- 自利偏差（self-serving bias）：成功归己（能力/努力），失败归外（运气/任务难度）——保护自尊但阻碍学习；
- 行为者-观察者之外：关系归因中的「消极比较错觉」、贬损受害者（just-world hypothesis 公正世界假设：受害者活该——维护「世界公平」信念以求心理安全）。

应用：解读他人负面行为前强制生成至少两个情境假设（他今天经历了什么？）；复盘失败先列可控因素再列外部因素；警惕公正世界假设——「他惨是因为他不够努力」常是自我防御而非分析。', '# 归因错误：基本归因错误与行动者-观察者不对称

海德（1958）开创归因理论：人像「朴素心理学家」，为行为寻找原因，沿三个维度：内部vs外部、稳定vs不稳定、可控vs不可控。
凯利三维协变理论（共变模型）：信息充分时，人用区别性（他也对别的项目这样？）、一致性（总是这样？）、一贯性（跨时间总是？）做归因。
系统性错误：
- 基本归因错误（Ross 1977）：解释他人行为时高估个人特质、低估情境（「他迟到因为他懒」）；解释自己时反之（「我迟到因为堵车」）——部分因为观察焦点差异（看他人时人是焦点，看自己时环境是背景）；
- 行动者-观察者不对称： Jones & Nisbett 跨文化验证（含东亚文化，程度略轻但存在）；
- 自利偏差（self-serving bias）：成功归己（能力/努力），失败归外（运气/任务难度）——保护自尊但阻碍学习；
- 行为者-观察者之外：关系归因中的「消极比较错觉」、贬损受害者（just-world hypothesis 公正世界假设：受害者活该——维护「世界公平」信念以求心理安全）。

应用：解读他人负面行为前强制生成至少两个情境假设（他今天经历了什么？）；复盘失败先列可控因素再列外部因素；警惕公正世界假设——「他惨是因为他不够努力」常是自我防御而非分析。
归因 基本归因错误 行动者观察者 自利偏差 海德的归因理论 权重影响函数 attribution fundamental attribution error', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attribution',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '归因', '基本归因错误', '行动者观察者', '自利偏差', '海德的归因理论', '权重影响函数', 'attribution', 'fundamental attribution error']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '9415e54d-ac08-5a6a-beea-d763973aad76', 'a1c86776-3736-577e-80cb-3c5d14bcafcf', '8c596ef7-263c-5633-9fa0-bb446d113a79', 'psych_philosophy', 1, '原理',
    NULL, NULL, 558, 678,
    '## 原理

原理：归因服务于两个目标——解释世界（控制感）与管理自我（自尊/归属）；知觉 salience（焦点效应）与动机性推理双重偏置，使「人=原因」成为默认 heuristic；校正靠结构化提问（情境清单、多维归因），而非意志力。', '## 原理

原理：归因服务于两个目标——解释世界（控制感）与管理自我（自尊/归属）；知觉 salience（焦点效应）与动机性推理双重偏置，使「人=原因」成为默认 heuristic；校正靠结构化提问（情境清单、多维归因），而非意志力。
归因 基本归因错误 行动者观察者 自利偏差 海德的归因理论 权重影响函数 attribution fundamental attribution error', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#psych_attribution',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:psychology', 'category_label:心理学', '归因', '基本归因错误', '行动者观察者', '自利偏差', '海德的归因理论', '权重影响函数', 'attribution', 'fundamental attribution error']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 爱的语言：五种表达与接收方式
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '07db9162-8b04-5438-b80c-516db89815cd', 'psych_philosophy', 'REFERENCE', '爱的语言：五种表达与接收方式', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '9b174aa6fe14b8d05659bed831df56c1e33d6e4a292891bf03468462f1e80666', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_love_languages',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["爱的语言", "查普曼", "肯定言语", "优质时间", "礼物", "服务的行动", "身体接触", "love languages"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_love_languages'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'e0dd4ab4-b6f5-5ebb-9106-c17721e57207', '07db9162-8b04-5438-b80c-516db89815cd', 'psych_philosophy', '爱的语言：五种表达与接收方式', 'psych_philosophy/rel_love_languages.md',
    'text/markdown', '.md', '9b174aa6fe14b8d05659bed831df56c1e33d6e4a292891bf03468462f1e80666', decode('2320e788b1e79a84e8afade8a880efbc9ae4ba94e7a78de8a1a8e8bebee4b88ee68ea5e694b6e696b9e5bc8f0a0ae79b96e7919ec2b7e69fa5e699aee69bbce3808ae788b1e79a84e8afade8a880e3808befbc9ae4babae6849fe79fa5e788b1e79a84e696b9e5bc8fe59084e69c89e5818fe5a5bdefbc8ce58886e4b8bae4ba94e7a78defbc9a0a312e20e882afe5ae9ae79a84e8a880e8afadefbc88776f726473206f662061666669726d6174696f6eefbc89efbc9ae3808ce68891e788b1e4bda0e3808de3808ce68891e4b8bae4bda0e9aa84e582b2e3808de38081e6849fe8b0a2e4b88ee9bc93e58ab1e79a84e585b7e4bd93e8af9de8afadefbc9b0a322e20e4bc98e8b4a8e697b6e997b4efbc887175616c6974792074696d65efbc89efbc9ae4b88de58f97e5b9b2e689b0e79a84e4b893e6b3a8e999aae4bcb4e28094e28094e4b880e8b5b7e5819ae4ba8be38081e6b7b1e5baa6e4baa4e8b088efbc9be6a0b8e5bf83e698afe3808ce6b3a8e6848fe58a9be59ca8e59cbae3808de8808ce99d9ee585b1e5a484e4b880e5aea4efbc9b0a332e20e694b6e588b0e7a4bce789a9efbc88726563656976696e67206769667473efbc89efbc9ae7a4bce789a9e698afe3808ce4bb96e59ca8e683b3e68891e3808de79a84e58fafe8a786e8b1a1e5be81efbc8ce4bbb7e580bce59ca8e794a8e5bf83e4b88de59ca8e4bbb7e6a0bcefbc9b0a342e20e69c8de58aa1e79a84e8a18ce58aa8efbc8861637473206f662073657276696365efbc89efbc9ae5819ae9a5ade38081e8b791e885bfe38081e4bfaee4b89ce8a5bfe28094e28094e3808ce5819ae3808de6af94e3808ce8afb4e3808de69bb4e69c89e58a9befbc9b0a352e20e8baabe4bd93e68ea5e8a7a6efbc88706879736963616c20746f756368efbc89efbc9ae789b5e6898be38081e68ba5e68ab1e38081e4be9de99da0efbc9be99d9ee680a7e68ea5e8a7a6e79a84e5ae89e585a8e6849fe58a9fe883bde380820ae585b3e994aee69cbae588b6efbc9ae6af8fe4b8aae4babae69c89e4b8bbe5afbce8afade8a880efbc88e9809ae5b8b8e5898d32efbc89efbc9be3808ce7bb99e587bae887aae5b7b1e5818fe5a5bde79a84e8afade8a880e3808de289a0e3808ce5afb9e696b9e6849fe79fa5e588b0e788b1e3808de28094e28094e5b8b8e8a781e99499e4bd8defbc9ae68891e5819ae4ba86e5be88e5a49ae5ae9ee4ba8befbc88e69c8de58aa1e79a84e8a18ce58aa8efbc89efbc8ce5afb9e696b9e58db4e8a789e5be97e4b88de8a2abe788b1efbc88e5a5b9e8a681e79a84e698afe4bc98e8b4a8e697b6e997b4efbc89e380820ae69fa5e699aee69bbce4b99fe8ada6e5918aefbc9ae788b1e79a84e8afade8a880e4b88de698afe5809fe58fa3efbc88e3808ce68891e8afb4e4ba86e68891e788b1e4bda0e68980e4bba5e5a49fe4ba86e3808defbc89efbc9be8afade8a880e58fafe4bba5e5908ee5a4a9e7bb83e4b9a0efbc8ce5b0a4e585b6e5afb9e696b9e5818fe5a5bde8808ce887aae5b7b1e9998ce7949fe79a84e982a3e7a78de380820a0ae5ba94e794a8efbc9ae79bb4e68ea5e997aee68896e8a782e5af9fe28094e28094e5afb9e696b9e5819ae4bb80e4b988e4ba8be697b6e8afb4e3808ce4bda0e79c9fe5a5bde3808defbc9fe982a3e9809ae5b8b8e698afe5a5b9e79a84e8afade8a880efbc9be8a1a8e8bebee788b1e697b6e588bbe6848fe794a8e5afb9e696b9e79a84e8afade8a880efbc88e7bb99206e6565647320e8afade8a880e79a84e4babae58f91e995bfe6b688e681afefbc8ce7bb992074696d6520e8afade8a880e79a84e4babae694bee4b88be6898be69cbaefbc89efbc9be586b2e7aa81e697b6e3808ce68891e794a8e68891e79a84e8afade8a880e8a1a8e8bebee788b1efbc8ce58db4e6b2a1e794a8e4bda0e79a84e8afade8a880e68ea5e694b6e3808de698afe5b8b8e8a781e5928ce8a7a3e58fa5e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae788b1e79a84e6849fe79fa5e698afe68ea5e694b6e7abafe8bf87e6bba4e28094e28094e5908ce6a0b7e79a84e68a95e585a5e7bb8fe8bf87e4b88de5908ce79a84e3808ce788b1e79a84e9a291e98193e3808de8a7a3e7a081efbc8ce4bfa1e58fb7e5bcbae5baa6e289a0e8a2abe6849fe79fa5e5bcbae5baa6efbc9be8a18ce4b8bae7bb8fe6b58ee5ada6e7b1bbe6af94efbc9ae8a1a8e8bebee68890e69cace5afb9e5b7b1e4bd8ee38081e5afb9e5afb9e696b9e6849fe79fa5e4bbb7e580bce9ab98efbc88e88ba5e58cb9e9858de585b6e5818fe5a5bdefbc89efbc9be7bb83e4b9a0e696b0e8afade8a880e6bf80e6b4bbe79a84e698afe3808ce588bbe6848fe585b1e68385e3808defbc8ce69cace8baabe58db3e585b3e7b3bbe68a95e8b584e4bfa1e58fb7e380820a', 'hex'),
    1772, 675,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_love_languages'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '916f1e3a-5762-525d-97c5-62c71e461811', 'e0dd4ab4-b6f5-5ebb-9106-c17721e57207', '07db9162-8b04-5438-b80c-516db89815cd', 'psych_philosophy', 0, '情感/亲密关系·爱的语言：五种表达与接收方式',
    NULL, NULL, 0, 561,
    '# 爱的语言：五种表达与接收方式

盖瑞·查普曼《爱的语言》：人感知爱的方式各有偏好，分为五种：
1. 肯定的言语（words of affirmation）：「我爱你」「我为你骄傲」、感谢与鼓励的具体话语；
2. 优质时间（quality time）：不受干扰的专注陪伴——一起做事、深度交谈；核心是「注意力在场」而非共处一室；
3. 收到礼物（receiving gifts）：礼物是「他在想我」的可视象征，价值在用心不在价格；
4. 服务的行动（acts of service）：做饭、跑腿、修东西——「做」比「说」更有力；
5. 身体接触（physical touch）：牵手、拥抱、依靠；非性接触的安全感功能。
关键机制：每个人有主导语言（通常前2）；「给出自己偏好的语言」≠「对方感知到爱」——常见错位：我做了很多实事（服务的行动），对方却觉得不被爱（她要的是优质时间）。
查普曼也警告：爱的语言不是借口（「我说了我爱你所以够了」）；语言可以后天练习，尤其对方偏好而自己陌生的那种。

应用：直接问或观察——对方做什么事时说「你真好」？那通常是她的语言；表达爱时刻意用对方的语言（给 needs 语言的人发长消息，给 time 语言的人放下手机）；冲突时「我用我的语言表达爱，却没用你的语言接收」是常见和解句。', '# 爱的语言：五种表达与接收方式

盖瑞·查普曼《爱的语言》：人感知爱的方式各有偏好，分为五种：
1. 肯定的言语（words of affirmation）：「我爱你」「我为你骄傲」、感谢与鼓励的具体话语；
2. 优质时间（quality time）：不受干扰的专注陪伴——一起做事、深度交谈；核心是「注意力在场」而非共处一室；
3. 收到礼物（receiving gifts）：礼物是「他在想我」的可视象征，价值在用心不在价格；
4. 服务的行动（acts of service）：做饭、跑腿、修东西——「做」比「说」更有力；
5. 身体接触（physical touch）：牵手、拥抱、依靠；非性接触的安全感功能。
关键机制：每个人有主导语言（通常前2）；「给出自己偏好的语言」≠「对方感知到爱」——常见错位：我做了很多实事（服务的行动），对方却觉得不被爱（她要的是优质时间）。
查普曼也警告：爱的语言不是借口（「我说了我爱你所以够了」）；语言可以后天练习，尤其对方偏好而自己陌生的那种。

应用：直接问或观察——对方做什么事时说「你真好」？那通常是她的语言；表达爱时刻意用对方的语言（给 needs 语言的人发长消息，给 time 语言的人放下手机）；冲突时「我用我的语言表达爱，却没用你的语言接收」是常见和解句。
爱的语言 查普曼 肯定言语 优质时间 礼物 服务的行动 身体接触 love languages', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_love_languages',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '爱的语言', '查普曼', '肯定言语', '优质时间', '礼物', '服务的行动', '身体接触', 'love languages']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'f744bb80-32b2-5a82-afa6-9e506040b1e0', 'e0dd4ab4-b6f5-5ebb-9106-c17721e57207', '07db9162-8b04-5438-b80c-516db89815cd', 'psych_philosophy', 1, '原理',
    NULL, NULL, 563, 675,
    '## 原理

原理：爱的感知是接收端过滤——同样的投入经过不同的「爱的频道」解码，信号强度≠被感知强度；行为经济学类比：表达成本对己低、对对方感知价值高（若匹配其偏好）；练习新语言激活的是「刻意共情」，本身即关系投资信号。', '## 原理

原理：爱的感知是接收端过滤——同样的投入经过不同的「爱的频道」解码，信号强度≠被感知强度；行为经济学类比：表达成本对己低、对对方感知价值高（若匹配其偏好）；练习新语言激活的是「刻意共情」，本身即关系投资信号。
爱的语言 查普曼 肯定言语 优质时间 礼物 服务的行动 身体接触 love languages', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_love_languages',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '爱的语言', '查普曼', '肯定言语', '优质时间', '礼物', '服务的行动', '身体接触', 'love languages']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 伴侣冲突：戈特曼「四骑士」与修复尝试
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '9bf349a3-f700-5439-aecf-e2646ea301c8', 'psych_philosophy', 'REFERENCE', '伴侣冲突：戈特曼「四骑士」与修复尝试', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '23efc538b19cdcb38244f5a653bcdb6e0c07bacbd5b21607997f0dcdad2f1c5e', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_conflict',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["戈特曼", "四骑士", "批评", " contempt  contempt", "防御", "冷战 筑墙", "stonewalling", "修复尝试", "5比1", "温柔开场", "Gottman"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_conflict'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '6fa862a8-a1e9-510a-ac0b-43c610b42273', '9bf349a3-f700-5439-aecf-e2646ea301c8', 'psych_philosophy', '伴侣冲突：戈特曼「四骑士」与修复尝试', 'psych_philosophy/rel_conflict.md',
    'text/markdown', '.md', '23efc538b19cdcb38244f5a653bcdb6e0c07bacbd5b21607997f0dcdad2f1c5e', decode('2320e4bcb4e4bea3e586b2e7aa81efbc9ae68888e789b9e69bbce3808ce59b9be9aa91e5a3abe3808de4b88ee4bfaee5a48de5b09de8af950a0ae7baa6e7bfb0c2b7e68888e789b9e69bbce5ae9ee9aa8ce5aea4e5afb9e696b0e4babae5a4abe5a687e79a84e7bab5e59091e8a782e5af9fefbc9ae9a284e6b58be7a6bbe5a99a2fe58886e6898be79a84e4b88de698afe586b2e7aa81e9a291e78e87efbc8ce8808ce698afe586b2e7aa81e4b8ade79a84e8a18ce4b8bae6a8a1e5bc8fefbc8ce58786e7a1aee78e87e7baa6393025e380820ae59b9be7a78de7a0b4e59d8fe680a7e6b29fe9809ae696b9e5bc8fefbc88e59b9be9aa91e5a3abefbc89efbc9a0a312e20e689b9e8af84efbc8863726974696369736defbc89efbc9ae694bbe587bbe4babae6a0bce8808ce99d9ee8a18ce4b8bae28094e28094e3808ce4bda0e680bbe698afe8bf99e4b988e887aae7a781e3808d7673e3808ce4bda0e4bb8ae6999ae6b2a1e58092e59e83e59cbeefbc8ce68891e5be88e5a4b1e69c9be3808defbc9b0a322e20e89491e8a786efbc88636f6e74656d7074efbc89efbc9ae58e8ce681b6e38081e598b2e8aebde38081e7bfbbe799bde79cbce38081e8b5b7e5a496e58fb7e38081e5b185e9ab98e4b8b4e4b88be28094e28094e69c80e5bcbae9a284e6b58be59ba0e5ad90efbc8ce4b894e4b88ee5afb9e696b9e5858de796abe58a9be4b88be9998defbc88e4bca0e69f93e79785e79787e78ab6e69bb4e5a49aefbc89e79bb8e585b3efbc9b0a332e20e998b2e5bea1efbc88646566656e736976656e657373efbc89efbc9ae58f97e5aeb3e88085e5bc8fe58f8de587bbe28094e28094e3808ce68891e6b2a1e5819a58e698afe59ba0e4b8ba59efbc8ce4bda0e887aae5b7b1e6898de280a6e280a6e3808defbc9b0a342e20e586b7e688982fe7ad91e5a299efbc8873746f6e6577616c6c696e67efbc89efbc9a205368757420646f776ee38081e59b9ee981bfe38081e78ea9e6898be69cbae28094e28094e5b8b8e59ba0e7949fe79086e6b39be6bba5efbc88646966667573652070687973696f6c6f676963616c2061726f7573616cefbc8ce5bf83e78e873e313030efbc89e8808ce69da5efbc8ce8afb4e4b88de587bae8af9de698afe7949fe79086e680a7e79a84efbc8ce4b88de698afe586b7e985b7e380820ae581a5e5bab7e4bcb4e4bea3e79a84e69bbfe4bba3e8a18ce4b8baefbc9a0a2d20e6b8a9e69f94e5bc80e59cbaefbc8868617273682073746172747570e28692736f66742073746172747570efbc89efbc9ae4bba5e3808ce68891e3808de5bc80e5a4b4e68f8fe8bfb0e4ba8be5ae9e2be6849fe58f972be585b7e4bd93e8afb7e6b182efbc9b0a2d20e8a1a8e8bebee6aca3e8b58fe4b88ee8b59ee7be8eefbc9ae697a5e5b8b8e7bbb4e68aa4e3808ce68385e6849fe993b6e8a18ce8b4a6e688b7e3808defbc88e7a7afe69e81e4ba92e58aa83ae6b688e69e81e4ba92e58aa8e28988353a3120e698afe7a8b3e5ae9ae585b3e7b3bbe79a84e6af94e4be8befbc9be58db1e69cbae69c9fe69bb4e4bd8ee4b99fe58fafefbc89efbc9b0a2d20e4bfaee5a48de5b09de8af95efbc8872657061697220617474656d707473efbc89efbc9ae586b2e7aa81e4b8ade4bbbbe4bd95e9998de4bd8ee781abe58a9be79a84e4bfa1e58fb7e28094e28094e5b9bde9bb98e38081e3808ce68891e4bbace69a82e5819ce4b880e4b88be3808de38081e3808ce68891e4b88de698afe982a3e4b8aae6848fe6809de3808de28094e28094e585b3e994aee4b88de698afe58f91e587bae8808ce698afe3808ce68ea5e694b6e3808defbc9be5b9b8e7a68fe4bcb4e4bea3e79a84e4bfaee5a48de5b09de8af95e8a2abe68ea5e58f97e78e87e698bee89197e69bb4e9ab98efbc9b0a2d20e7949fe79086e6b39be6bba5e697b6e58d8fe59586e69a82e5819cefbc9ae887b3e5b09132302d3330e58886e9929fefbc88e5bf83e78e87e9998de59b9ee99c80e8a681e697b6e997b4efbc89efbc8ce69c9fe997b4e4b88de5819ae586b3e5ae9ae38081e4b88de8bfbde5a0b5efbc9b0a2d20e586b2e7aa81e5908ee5a48de79b98efbc9ae8b088e3808ce58f91e7949fe4ba86e4bb80e4b988e38081e68891e79a84e8b4a3e4bbbbe983a8e58886e38081e4b88be6aca1e6808ee4b988e5819ae3808de380820a0ae5ba94e794a8efbc9ae4ba89e590b5e58d87e7baa7e697b6e8af86e588abe9aa91e5a3abe5908de7a7b0efbc88e3808ce68891e4bbace59ca8e689b9e8af84e6a8a1e5bc8fe3808defbc89efbc9be5bcbae588b6e4bdbfe794a8e3808ce68891e99988e8bfb02be585b7e4bd93e8afb7e6b182e3808defbc9be8a2abe5afb9e696b9e4bfaee5a48de5b09de8af95efbc88e593aae68095e698afe7aca8e68b99e79a84e78ea9e7ac91efbc89e697b6efbc8ce7bb99e99da2e5ad90e68ea5e4bd8fefbc9be5bf83e78e87e9a399e58d87e5b0b1e5968ae69a82e5819ce5b9b6e6988ee7a1aee59b9ee69da5e697b6e997b4e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae89491e8a786e4b88ee689b9e8af84e68a8ae6b29fe9809ae4bb8ee3808ce8a7a3e586b3e997aee9a298e3808de58887e68da2e4b8bae3808ce59cb0e4bd8de694bbe587bbe3808defbc8ce8a7a6e58f91e5afb9e696b9e79a84e5a881e88381e58f8de5ba94efbc88e68898e696972fe98083e8b7912fe583b5e6adbbefbc89efbc8ce8aea4e79fa5e8b584e6ba90207368757420646f776eefbc8ce4bfa1e681afe4bca0e98092e5bd92e99bb6efbc9be4bfaee5a48de5b09de8af95e698afe585b3e7b3bbe4b8ade79a84e3808ce5858de796abe7b3bbe7bb9fe5b08fe58982e9878fe3808de28094e28094e9ab98e9a291e4bd8ee5bcbae5baa6e69ab4e99cb2e9998de4bd8ee995bfe69c9fe6958fe6849fe5baa6efbc9b353a31e6af94e4be8be58db3e6ada3e8b49fe5bcbae58c96e6af94e28094e28094e585b3e7b3bbe4b8ade8b49fe99da2e4bfa1e58fb7e79a84e8beb9e99985e69d83e9878de8bf9ce9ab98e4ba8ee6ada3e99da2e380820a', 'hex'),
    2233, 884,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_conflict'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b4b1d9c3-7a29-5459-bed3-44a4f837383c', '6fa862a8-a1e9-510a-ac0b-43c610b42273', '9bf349a3-f700-5439-aecf-e2646ea301c8', 'psych_philosophy', 0, '情感/亲密关系·伴侣冲突：戈特曼「四骑士」与修复尝试',
    NULL, NULL, 0, 738,
    '# 伴侣冲突：戈特曼「四骑士」与修复尝试

约翰·戈特曼实验室对新人夫妇的纵向观察：预测离婚/分手的不是冲突频率，而是冲突中的行为模式，准确率约90%。
四种破坏性沟通方式（四骑士）：
1. 批评（criticism）：攻击人格而非行为——「你总是这么自私」vs「你今晚没倒垃圾，我很失望」；
2. 蔑视（contempt）：厌恶、嘲讽、翻白眼、起外号、居高临下——最强预测因子，且与对方免疫力下降（传染病症状更多）相关；
3. 防御（defensiveness）：受害者式反击——「我没做X是因为Y，你自己才……」；
4. 冷战/筑墙（stonewalling）： Shut down、回避、玩手机——常因生理泛滥（diffuse physiological arousal，心率>100）而来，说不出话是生理性的，不是冷酷。
健康伴侣的替代行为：
- 温柔开场（harsh startup→soft startup）：以「我」开头描述事实+感受+具体请求；
- 表达欣赏与赞美：日常维护「情感银行账户」（积极互动:消极互动≈5:1 是稳定关系的比例；危机期更低也可）；
- 修复尝试（repair attempts）：冲突中任何降低火力的信号——幽默、「我们暂停一下」、「我不是那个意思」——关键不是发出而是「接收」；幸福伴侣的修复尝试被接受率显著更高；
- 生理泛滥时协商暂停：至少20-30分钟（心率降回需要时间），期间不做决定、不追堵；
- 冲突后复盘：谈「发生了什么、我的责任部分、下次怎么做」。

应用：争吵升级时识别骑士名称（「我们在批评模式」）；强制使用「我陈述+具体请求」；被对方修复尝试（哪怕是笨拙的玩笑）时，给面子接住；心率飙升就喊暂停并明确回来时间。', '# 伴侣冲突：戈特曼「四骑士」与修复尝试

约翰·戈特曼实验室对新人夫妇的纵向观察：预测离婚/分手的不是冲突频率，而是冲突中的行为模式，准确率约90%。
四种破坏性沟通方式（四骑士）：
1. 批评（criticism）：攻击人格而非行为——「你总是这么自私」vs「你今晚没倒垃圾，我很失望」；
2. 蔑视（contempt）：厌恶、嘲讽、翻白眼、起外号、居高临下——最强预测因子，且与对方免疫力下降（传染病症状更多）相关；
3. 防御（defensiveness）：受害者式反击——「我没做X是因为Y，你自己才……」；
4. 冷战/筑墙（stonewalling）： Shut down、回避、玩手机——常因生理泛滥（diffuse physiological arousal，心率>100）而来，说不出话是生理性的，不是冷酷。
健康伴侣的替代行为：
- 温柔开场（harsh startup→soft startup）：以「我」开头描述事实+感受+具体请求；
- 表达欣赏与赞美：日常维护「情感银行账户」（积极互动:消极互动≈5:1 是稳定关系的比例；危机期更低也可）；
- 修复尝试（repair attempts）：冲突中任何降低火力的信号——幽默、「我们暂停一下」、「我不是那个意思」——关键不是发出而是「接收」；幸福伴侣的修复尝试被接受率显著更高；
- 生理泛滥时协商暂停：至少20-30分钟（心率降回需要时间），期间不做决定、不追堵；
- 冲突后复盘：谈「发生了什么、我的责任部分、下次怎么做」。

应用：争吵升级时识别骑士名称（「我们在批评模式」）；强制使用「我陈述+具体请求」；被对方修复尝试（哪怕是笨拙的玩笑）时，给面子接住；心率飙升就喊暂停并明确回来时间。
戈特曼 四骑士 批评  contempt  contempt 防御 冷战 筑墙 stonewalling 修复尝试 5比1 温柔开场 Gottman', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_conflict',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '戈特曼', '四骑士', '批评', ' contempt  contempt', '防御', '冷战 筑墙', 'stonewalling', '修复尝试']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '687ca92e-b858-51ee-9a91-7b1a3bcb4f92', '6fa862a8-a1e9-510a-ac0b-43c610b42273', '9bf349a3-f700-5439-aecf-e2646ea301c8', 'psych_philosophy', 1, '原理',
    NULL, NULL, 740, 884,
    '## 原理

原理：蔑视与批评把沟通从「解决问题」切换为「地位攻击」，触发对方的威胁反应（战斗/逃跑/僵死），认知资源 shut down，信息传递归零；修复尝试是关系中的「免疫系统小剂量」——高频低强度暴露降低长期敏感度；5:1比例即正负强化比——关系中负面信号的边际权重远高于正面。', '## 原理

原理：蔑视与批评把沟通从「解决问题」切换为「地位攻击」，触发对方的威胁反应（战斗/逃跑/僵死），认知资源 shut down，信息传递归零；修复尝试是关系中的「免疫系统小剂量」——高频低强度暴露降低长期敏感度；5:1比例即正负强化比——关系中负面信号的边际权重远高于正面。
戈特曼 四骑士 批评  contempt  contempt 防御 冷战 筑墙 stonewalling 修复尝试 5比1 温柔开场 Gottman', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_conflict',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '戈特曼', '四骑士', '批评', ' contempt  contempt', '防御', '冷战 筑墙', 'stonewalling', '修复尝试']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 亲密关系中的边界：融合与独立的平衡
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '8098684d-4ebe-5ebf-93fc-8003caf51e6f', 'psych_philosophy', 'REFERENCE', '亲密关系中的边界：融合与独立的平衡', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '461a31a781c0570fa5bac1a573c4426306b47f7c2bc481c370df8c71dc1e2f54', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_boundaries',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["边界", "自我分化", " Bowen", " Schnarch", "讨好", "讨好型人格", "assertive", "课题", "boundaries", "differentiation"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_boundaries'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '26150091-c0a9-5d21-857b-e0aa4f866227', '8098684d-4ebe-5ebf-93fc-8003caf51e6f', 'psych_philosophy', '亲密关系中的边界：融合与独立的平衡', 'psych_philosophy/rel_boundaries.md',
    'text/markdown', '.md', '461a31a781c0570fa5bac1a573c4426306b47f7c2bc481c370df8c71dc1e2f54', decode('2320e4bab2e5af86e585b3e7b3bbe4b8ade79a84e8beb9e7958cefbc9ae89e8de59088e4b88ee78bace7ab8be79a84e5b9b3e8a1a10a0ae4bab2e5af86e585b3e7b3bbe79a84e7bb8fe585b8e79f9be79bbeefbc9ae99da0e8bf91e99c80e8a681e89e8de59088e6849fefbc8ce78bace7ab8be887aae68891e58f88e99c80e8a681e8beb9e7958ce38082e5aeb6e5baade7b3bbe7bb9fe79086e8aebaefbc88e9b28de681a9efbc89e6a682e5bfb5e3808ce887aae68891e58886e58c96efbc88646966666572656e74696174696f6e206f662073656c66efbc89e3808defbc9ae59ca8e4bab2e5af86e4b8ade4bf9de68c81e887aae4b8bbe28094e28094e697a2e883bde6b7b1e5baa6e68385e6849fe8bf9ee68ea5efbc8ce58f88e4b88de8a2abe5afb9e696b9e68385e7bbaae6b7b9e6b2a1e38081e4b88de99da0e5afb9e696b9e7a1aee8aea4e887aae68891e4bbb7e580bce380820ae8beb9e7958ce5b182e6aca1efbc9a0a2d20e8baabe4bd932fe697b6e997b42fe7b2bee58a9be8beb9e7958cefbc9ae68891e79a84e697b6e997b4e38081e8baabe4bd93e38081e8b584e6ba90e794b1e68891e58886e9858defbc9be3808ce5b8aee3808de4b88ee3808ce8a2abe8a681e6b182e3808de79a84e58cbae588abe59ca8e4ba8ee887aae684bfe4b88ee58fafe68c81e7bbadefbc9b0a2d20e68385e7bbaae8beb9e7958cefbc9ae68891e58fafe4bba5e585b3e5bf83e4bda0e79a84e68385e7bbaaefbc8ce4bd86e4b88de5bf85e4b8bae5ae83e8b49fe8b4a3efbc9be3808ce4bda0e79a84e68385e7bbaae698afe4bda0e79a84efbc8ce68891e79a84e68385e7bbaae698afe68891e79a84efbc8ce68891e4bbace58fafe4bba5e585b1e5908ce68c81e69c89e3808defbc9b0a2d20e4bbb7e580bce8a7822fe4bfa1e5bfb5e8beb9e7958cefbc9ae68891e58fafe4bba5e4b88de8aea4e5908ce4bd86e4b88de694b9e980a0efbc9b0a2d20e8b4a3e4bbbbe8beb9e7958cefbc88e998bfe5beb7e58b92e8afbee9a298e58886e7a6bbefbc89efbc9ae8bf99e698afe8b081e79a84e8afbee9a298efbc9fe79c8be3808ce7bb93e69e9ce794b1e8b081e689bfe68b85e38081e794b1e8b081e99da2e5afb9e3808de28094e28094e5afb9e696b9e79a84e4babae7949fe98089e68ba9e698afe5afb9e696b9e8afbee9a298efbc8ce68891e58fafe4bba5e694afe68c81e4bd86e4b88de4bba3e58ab3e38081e4b88de784a6e89991e5a496e58c85e380820ae8aea8e5a5bde6a8a1e5bc8fefbc886661776e20726573706f6e7365efbc89efbc9ae794a8e6bba1e8b6b3e4bb96e4babae981bfe5858de586b2e7aa81e4b88ee68a9be5bc83e784a6e89991efbc9be4bba3e4bbb7e698af20726573656e746d656e7420e7b4afe7a7afe38081e887aae68891e6b688e5a4b1e38081e585b3e7b3bbe5a4b1e8a1a1efbc88e7bb99e4ba882de7b4a2e58f96e5a4b1e8a1a1e588b0e99888e580bce5908ee78886e58f91e68896e586b7e6bca0efbc89e380820ae7bb83e4b9a0efbc9a0a2d20e3808ce6b8a9e5928ce8808ce59d9ae5ae9ae3808de68b92e7bb9de6a8a1e69dbfefbc9ae882afe5ae9ae585b3e7b3bb2be99988e8bfb0e4ba8be5ae9e2fe6849fe58f972be6988ee7a1aee68b92e7bb9de68896e69bbfe4bba3e696b9e6a188efbc88e3808ce68891e5be88e683b3e999aae4bda0efbc8ce4bd86e8bf99e591a8e68891e79a84e5ae89e68e92e6bba1e4ba86efbc8ce4b88be591a8e4b889e58fafe4bba5e59097efbc9fe3808defbc89efbc9b0a2d20e58cbae58886e3808ce68b92e7bb9de8bf99e4bbb6e4ba8be3808de4b88ee3808ce68b92e7bb9de8bf99e4b8aae4babae3808defbc9b0a2d20e8beb9e7958ce58d87e7baa7e4bfa1e58fb7efbc9ae5908ce4b880e8afb7e6b182e8bf9ee7bbade8aea9e887aae5b7b1e58b89e5bcbae28692e8afb4e6988ee8beb9e7958ce697a9e5b7b2e5a4b1e5ae88efbc8ce697a9e8afb4e6af94e6999ae78886e5a5bde380820a0ae5ba94e794a8efbc9ae5bd93e3808ce68891e5ba94e8afa5e3808de9a291e7b981e587bae78eb0e697b6e6a380e69fa5e698afe590a6e58685e58c96e4ba86e4bb96e4babae69c9fe5be85efbc9be7bb83e4b9a0e58588e5bbb6e8bf9fe59b9ee5ba94efbc88e3808ce68891e79c8be4b880e4b88be5ae89e68e92e3808defbc89e7bb99e887aae5b7b1e98089e68ba9e69d83efbc9be5afb9e696b9e8b68ae7958ce697b6e58588e68f8fe8bfb0e8a18ce4b8bae5868de8a1a8e8bebee5bdb1e5938defbc8ce69c80e5908ee68f90e8afb7e6b182e28094e28094e4b88de68c87e8b4a3e4babae6a0bce380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae581a5e5bab7e4bab2e5af86efbc9de4b8a4e4b8aae69c89e8beb9e7958ce79a84e887aae68891e887aae684bfe89e8de59088efbc8ce8808ce99d9ee4b8a4e4b8aae58d8ae4babae79a84e89e8de59088efbc88e4be9de8b596e585b1e7949fefbc89efbc9be8beb9e7958ce698afe585b3e7b3bbe79a84e59fbae7a180e8aebee696bde8808ce99d9ee5a299e5a381e28094e28094e5ae83e5ae9ae4b989e3808ce68891e5a682e4bd95e8a2abe5b08ae9878de59cb0e5afb9e5be85e3808defbc9be887aae68891e58886e58c96e6b0b4e5b9b3e586b3e5ae9ae586b2e7aa81e697b6e883bde590a6e3808ce59ca8e59cbae4b88ae3808de8808ce4b88de98083e4b88de5909eefbc9be8aea8e5a5bde698afe784a6e89991e9a9b1e58aa8e79a84e79fade69c9fe5ae89e585a8e7ad96e795a5efbc8ce995bfe69c9fe7a0b4e59d8fe4ba92e683a0efbc88e4ba92e683a0e8a784e88c83e8a2abe58d95e696b9e99da2e7a0b4e59d8fe28692e58685e7969ae4b88ee680a8e681a8efbc89e380820a', 'hex'),
    2115, 767,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_boundaries'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'd9510aa4-b43a-5781-acd9-8643b89299dd', '26150091-c0a9-5d21-857b-e0aa4f866227', '8098684d-4ebe-5ebf-93fc-8003caf51e6f', 'psych_philosophy', 0, '情感/亲密关系·亲密关系中的边界：融合与独立的平衡',
    NULL, NULL, 0, 625,
    '# 亲密关系中的边界：融合与独立的平衡

亲密关系的经典矛盾：靠近需要融合感，独立自我又需要边界。家庭系统理论（鲍恩）概念「自我分化（differentiation of self）」：在亲密中保持自主——既能深度情感连接，又不被对方情绪淹没、不靠对方确认自我价值。
边界层次：
- 身体/时间/精力边界：我的时间、身体、资源由我分配；「帮」与「被要求」的区别在于自愿与可持续；
- 情绪边界：我可以关心你的情绪，但不必为它负责；「你的情绪是你的，我的情绪是我的，我们可以共同持有」；
- 价值观/信念边界：我可以不认同但不改造；
- 责任边界（阿德勒课题分离）：这是谁的课题？看「结果由谁承担、由谁面对」——对方的人生选择是对方课题，我可以支持但不代劳、不焦虑外包。
讨好模式（fawn response）：用满足他人避免冲突与抛弃焦虑；代价是 resentment 累积、自我消失、关系失衡（给予-索取失衡到阈值后爆发或冷漠）。
练习：
- 「温和而坚定」拒绝模板：肯定关系+陈述事实/感受+明确拒绝或替代方案（「我很想陪你，但这周我的安排满了，下周三可以吗？」）；
- 区分「拒绝这件事」与「拒绝这个人」；
- 边界升级信号：同一请求连续让自己勉强→说明边界早已失守，早说比晚爆好。

应用：当「我应该」频繁出现时检查是否内化了他人期待；练习先延迟回应（「我看一下安排」）给自己选择权；对方越界时先描述行为再表达影响，最后提请求——不指责人格。', '# 亲密关系中的边界：融合与独立的平衡

亲密关系的经典矛盾：靠近需要融合感，独立自我又需要边界。家庭系统理论（鲍恩）概念「自我分化（differentiation of self）」：在亲密中保持自主——既能深度情感连接，又不被对方情绪淹没、不靠对方确认自我价值。
边界层次：
- 身体/时间/精力边界：我的时间、身体、资源由我分配；「帮」与「被要求」的区别在于自愿与可持续；
- 情绪边界：我可以关心你的情绪，但不必为它负责；「你的情绪是你的，我的情绪是我的，我们可以共同持有」；
- 价值观/信念边界：我可以不认同但不改造；
- 责任边界（阿德勒课题分离）：这是谁的课题？看「结果由谁承担、由谁面对」——对方的人生选择是对方课题，我可以支持但不代劳、不焦虑外包。
讨好模式（fawn response）：用满足他人避免冲突与抛弃焦虑；代价是 resentment 累积、自我消失、关系失衡（给予-索取失衡到阈值后爆发或冷漠）。
练习：
- 「温和而坚定」拒绝模板：肯定关系+陈述事实/感受+明确拒绝或替代方案（「我很想陪你，但这周我的安排满了，下周三可以吗？」）；
- 区分「拒绝这件事」与「拒绝这个人」；
- 边界升级信号：同一请求连续让自己勉强→说明边界早已失守，早说比晚爆好。

应用：当「我应该」频繁出现时检查是否内化了他人期待；练习先延迟回应（「我看一下安排」）给自己选择权；对方越界时先描述行为再表达影响，最后提请求——不指责人格。
边界 自我分化  Bowen  Schnarch 讨好 讨好型人格 assertive 课题 boundaries differentiation', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_boundaries',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '边界', '自我分化', ' Bowen', ' Schnarch', '讨好', '讨好型人格', 'assertive', '课题']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'f0104c73-cee3-515f-a73d-bc60619d10a2', '26150091-c0a9-5d21-857b-e0aa4f866227', '8098684d-4ebe-5ebf-93fc-8003caf51e6f', 'psych_philosophy', 1, '原理',
    NULL, NULL, 627, 767,
    '## 原理

原理：健康亲密＝两个有边界的自我自愿融合，而非两个半人的融合（依赖共生）；边界是关系的基础设施而非墙壁——它定义「我如何被尊重地对待」；自我分化水平决定冲突时能否「在场上」而不逃不吞；讨好是焦虑驱动的短期安全策略，长期破坏互惠（互惠规范被单方面破坏→内疚与怨恨）。', '## 原理

原理：健康亲密＝两个有边界的自我自愿融合，而非两个半人的融合（依赖共生）；边界是关系的基础设施而非墙壁——它定义「我如何被尊重地对待」；自我分化水平决定冲突时能否「在场上」而不逃不吞；讨好是焦虑驱动的短期安全策略，长期破坏互惠（互惠规范被单方面破坏→内疚与怨恨）。
边界 自我分化  Bowen  Schnarch 讨好 讨好型人格 assertive 课题 boundaries differentiation', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_boundaries',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '边界', '自我分化', ' Bowen', ' Schnarch', '讨好', '讨好型人格', 'assertive', '课题']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 恋爱中的依恋模式与「追-逃循环」
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '76234587-b71d-5634-a943-4c3cfe79a217', 'psych_philosophy', 'REFERENCE', '恋爱中的依恋模式与「追-逃循环」', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '31753ef522c98b47d181ad42650f1bf03db0a83678a35db9f5c6b9aef8258054', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attachment_romance',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["依恋风格", "焦虑型", "回避型", "追逃循环", "安全基地", "安全港湾", "习得性安全", "anxious", "avoidant", "attachment"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_attachment_romance'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '8624d9cd-eda2-553d-bb96-ed68e874f04f', '76234587-b71d-5634-a943-4c3cfe79a217', 'psych_philosophy', '恋爱中的依恋模式与「追-逃循环」', 'psych_philosophy/rel_attachment_romance.md',
    'text/markdown', '.md', '31753ef522c98b47d181ad42650f1bf03db0a83678a35db9f5c6b9aef8258054', decode('2320e6818be788b1e4b8ade79a84e4be9de6818be6a8a1e5bc8fe4b88ee3808ce8bfbd2de98083e5beaae78eafe3808d0a0ae68890e4babae4be9de6818be59b9be9a38ee6a0bce59ca8e6818be788b1e4b8ade79a84e585b8e59e8be8a18ce4b8baefbc9a0a2d20e5ae89e585a8e59e8befbc88e7baa635352d363025e4babae58fa3efbc89efbc9ae883bde8a1a8e8bebee99c80e6b182e38081e883bde5aeb9e5bf8de586b2e7aa81e38081e5afb9e696b9e99c80e8a681e697b6e99da0e8bf91e38081e78bace5a484e697b6e4b88de68190e6858cefbc9b0a2d20e784a6e89991e59e8befbc88e797b4e8bfb7e59e8befbc89efbc9ae5afb9e585b3e7b3bbe5a881e88381e9ab98e5baa6e6958fe6849fefbc8ce99c80e8a681e9a291e7b981e7a1aee8aea4efbc88e6b688e681afe59b9ee5a48de9809fe5baa63de788b1e79a84e8af81e68daeefbc89efbc8ce586b2e7aa81e697b6e58d87e7baa7e6b182e585b3e6b3a8efbc8ce5aeb3e68095e8a2abe68a9be5bc83e4bd86e3808ce8af81e6988ee3808de8a18ce4b8baefbc88e8af95e68ea2e38081e997b9efbc89e58f8de8808ce68ea8e8bf9ce5afb9e696b9efbc9b0a2d20e59b9ee981bfe59e8befbc88e7968fe7a6bbe59e8befbc89efbc9ae68a8ae78bace7ab8be7ad89e5908ce4ba8ee5ae89e585a8efbc8ce586b2e7aa81e697b6e98080e7bca9e38081e6b289e9bb98e38081e59f8be5a4b4e5819ae4ba8befbc8ce58e8be68a91e99c80e6b182e588b0e9babbe69ca8efbc9be794a8e3808ce68891e4b88de99c80e8a681e3808de998b2e5bea1e8a2abe68b92e7bb9de79a84e88486e5bcb1e6849fefbc9b0a2d20e6b7b7e4b9b1e59e8befbc9ae697a2e6b8b4e69c9be58f88e68190e683a7efbc8ce8a18ce4b8bae79f9be79bbee4b88de58fafe9a284e6b58be380820ae8bfbd2de98083e5beaae78eafefbc88616e78696f75732d61766f6964616e742074726170efbc89efbc9ae784a6e89991e59e8be8bfbdefbc88e8a681e8afb4e6b395e38081e8a681e59b9ee5ba94efbc89e28692e59b9ee981bfe59e8be6849fe588b0e8a2abe68c87e8b4a3e8808ce98083efbc88e6b289e9bb98e38081e7a6bbe5bc80e78eb0e59cbaefbc89e28692e8bfbde5be97e69bb4e7b4a7e28692e98083e5be97e69bb4e8bf9cefbc9be58f8ce696b9e59084e887aae6bf80e6b4bbe5afb9e696b9e69c80e59d8fe79a84e4b880e99da2efbc9ae8bfbde88085e698bee5be97e3808ce697a0e79086e58f96e997b9e3808defbc8ce98083e88085e698bee5be97e3808ce586b7e985b7e697a0e68385e3808de38082e6b3a8e6848fefbc9ae8bf99e4b88de99990e4ba8ee784a6e89991c397e59b9ee981bfe9858de5afb9efbc8ce784a6e89991c397e784a6e89991e4b99fe4ba92e79bb8e6b688e88097efbc8ce59b9ee981bfc397e59b9ee981bfe58899e585b3e7b3bbe6b7a1e58c96e4b8bae5aea4e58f8be380820ae68993e7a0b4e5beaae78eafefbc9a0a2d20e8af86e588abe3808ce8bf99e698afe4be9de6818be7b3bbe7bb9fe59ca8e5938defbc8ce4b88de698afe79cbce5898de8bf99e4b8aae4babae3808defbc9b0a2d20e784a6e89991e696b9e7bb83e4b9a0efbc9ae5bbb6e8bf9fe8bfbde997aeefbc8ce58588e887aae68891e5ae89e68a9ae5868de8a1a8e8bebee99c80e6b182efbc88e3808ce68891e78eb0e59ca8e69c89e782b9e4b88de5ae89efbc8ce99c80e8a681e68ab1e4b880e4b88befbc8ce4b88de698afe8a681e4bda0e5819ae4bb80e4b988e3808defbc89efbc9b0a2d20e59b9ee981bfe696b9e7bb83e4b9a0efbc9ae68aa5e5918ae887aae5b7b1e79a84e98080e7bca9e698afe3808ce99c80e8a681e586b7e99d99e697b6e997b4e3808de8808ce99d9ee3808ce68b92e7bb9de4bda0e3808defbc8ce5b9b6e7bb99e587bae59b9ee69da5e697b6e997b4efbc88e3808ce68891e99c80e8a6813230e58886e9929fefbc8ce4b98be5908ee68891e4bbace7bba7e7bbade3808defbc89efbc9b0a2d20e58f8ce696b9e7baa6e5ae9ae3808ce69a82e5819ce69a97e58fb7e3808defbc9b0a2d20e5ae89e585a8e59fbae59cb0efbc887365637572652062617365efbc89e4b88ee5ae89e585a8e5b8a6efbc887361666520686176656eefbc89e58a9fe883bdefbc9ae5afb9e696b9e587bae58f91e68ea2e7b4a2e697b6e698afe59fbae59cb0efbc8ce5afb9e696b9e58f97e68cabe697b6e698afe6b8afe6b9bee28094e28094e4be9de6818be79086e8aebae79a84e6a0b8e5bf83e58a9fe883bde68f8fe8bfb0e380820a0ae5ba94e794a8efbc9ae586b2e7aa81e5908ee5a48de79b98e3808ce5889ae6898de593aae4b8aae78eafe88a82e8bf9be585a5e4ba86e5beaae78eafe3808defbc9be68a8ae5afb9e696b9e79a84e98080e7bca9e9878de8af91e4b8bae3808ce8b083e88a82e7ad96e795a5e3808de8808ce99d9ee3808ce4b88de788b1e3808defbc9be68a8ae887aae5b7b1e79a84e68190e6858ce9878de8af91e4b8bae3808ce4be9de6818be8ada6e68aa5e3808de8808ce99d9ee3808ce4ba8be5ae9ee3808de380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae68890e4babae6b5aae6bcabe585b3e7b3bbe9878de6bc94e697a9e69c9fe4be9de6818be7ad96e795a5efbc88e58685e983a8e5b7a5e4bd9ce6a8a1e59e8be79a84e590afe58aa8e69588e5ba94efbc89efbc8ce4bd86e6a8a1e59e8be58fafe7bb8fe3808ce4bfaee6ada3e680a7e68385e6849fe7bb8fe9aa8ce3808de69bb4e696b0e28094e28094e58fafe9a284e6b58be79a84e59b9ee5ba94e38081e5ae89e585a8e79a84e69a82e5819ce4b88ee4bfaee5a48defbc8ce98090e6aca1e9878de58699e3808ce99da0e8bf913de5ae89e585a82fe586b2e7aa813de8a2abe68a9be5bc83e3808de79a84e9a284e6b58befbc9be8af86e588abe5beaae78eafe69cace8baabe5b0b1e698afe58583e8aea4e79fa5efbc8ce68a8ae887aae58aa8e58f8de5ba94e58f98e68890e58fafe98089e58f8de5ba94e380820a', 'hex'),
    2214, 805,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attachment_romance'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'c4b293f3-875f-5dd7-869c-3818658a58fe', '8624d9cd-eda2-553d-bb96-ed68e874f04f', '76234587-b71d-5634-a943-4c3cfe79a217', 'psych_philosophy', 0, '情感/亲密关系·恋爱中的依恋模式与「追-逃循环」',
    NULL, NULL, 0, 684,
    '# 恋爱中的依恋模式与「追-逃循环」

成人依恋四风格在恋爱中的典型行为：
- 安全型（约55-60%人口）：能表达需求、能容忍冲突、对方需要时靠近、独处时不恐慌；
- 焦虑型（痴迷型）：对关系威胁高度敏感，需要频繁确认（消息回复速度=爱的证据），冲突时升级求关注，害怕被抛弃但「证明」行为（试探、闹）反而推远对方；
- 回避型（疏离型）：把独立等同于安全，冲突时退缩、沉默、埋头做事，压抑需求到麻木；用「我不需要」防御被拒绝的脆弱感；
- 混乱型：既渴望又恐惧，行为矛盾不可预测。
追-逃循环（anxious-avoidant trap）：焦虑型追（要说法、要回应）→回避型感到被指责而逃（沉默、离开现场）→追得更紧→逃得更远；双方各自激活对方最坏的一面：追者显得「无理取闹」，逃者显得「冷酷无情」。注意：这不限于焦虑×回避配对，焦虑×焦虑也互相消耗，回避×回避则关系淡化为室友。
打破循环：
- 识别「这是依恋系统在响，不是眼前这个人」；
- 焦虑方练习：延迟追问，先自我安抚再表达需求（「我现在有点不安，需要抱一下，不是要你做什么」）；
- 回避方练习：报告自己的退缩是「需要冷静时间」而非「拒绝你」，并给出回来时间（「我需要20分钟，之后我们继续」）；
- 双方约定「暂停暗号」；
- 安全基地（secure base）与安全带（safe haven）功能：对方出发探索时是基地，对方受挫时是港湾——依恋理论的核心功能描述。

应用：冲突后复盘「刚才哪个环节进入了循环」；把对方的退缩重译为「调节策略」而非「不爱」；把自己的恐慌重译为「依恋警报」而非「事实」。', '# 恋爱中的依恋模式与「追-逃循环」

成人依恋四风格在恋爱中的典型行为：
- 安全型（约55-60%人口）：能表达需求、能容忍冲突、对方需要时靠近、独处时不恐慌；
- 焦虑型（痴迷型）：对关系威胁高度敏感，需要频繁确认（消息回复速度=爱的证据），冲突时升级求关注，害怕被抛弃但「证明」行为（试探、闹）反而推远对方；
- 回避型（疏离型）：把独立等同于安全，冲突时退缩、沉默、埋头做事，压抑需求到麻木；用「我不需要」防御被拒绝的脆弱感；
- 混乱型：既渴望又恐惧，行为矛盾不可预测。
追-逃循环（anxious-avoidant trap）：焦虑型追（要说法、要回应）→回避型感到被指责而逃（沉默、离开现场）→追得更紧→逃得更远；双方各自激活对方最坏的一面：追者显得「无理取闹」，逃者显得「冷酷无情」。注意：这不限于焦虑×回避配对，焦虑×焦虑也互相消耗，回避×回避则关系淡化为室友。
打破循环：
- 识别「这是依恋系统在响，不是眼前这个人」；
- 焦虑方练习：延迟追问，先自我安抚再表达需求（「我现在有点不安，需要抱一下，不是要你做什么」）；
- 回避方练习：报告自己的退缩是「需要冷静时间」而非「拒绝你」，并给出回来时间（「我需要20分钟，之后我们继续」）；
- 双方约定「暂停暗号」；
- 安全基地（secure base）与安全带（safe haven）功能：对方出发探索时是基地，对方受挫时是港湾——依恋理论的核心功能描述。

应用：冲突后复盘「刚才哪个环节进入了循环」；把对方的退缩重译为「调节策略」而非「不爱」；把自己的恐慌重译为「依恋警报」而非「事实」。
依恋风格 焦虑型 回避型 追逃循环 安全基地 安全港湾 习得性安全 anxious avoidant attachment', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attachment_romance',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '依恋风格', '焦虑型', '回避型', '追逃循环', '安全基地', '安全港湾', '习得性安全', 'anxious']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b992c051-5a3e-5299-ae67-e18cb81709ec', '8624d9cd-eda2-553d-bb96-ed68e874f04f', '76234587-b71d-5634-a943-4c3cfe79a217', 'psych_philosophy', 1, '原理',
    NULL, NULL, 686, 805,
    '## 原理

原理：成人浪漫关系重演早期依恋策略（内部工作模型的启动效应），但模型可经「修正性情感经验」更新——可预测的回应、安全的暂停与修复，逐次重写「靠近=安全/冲突=被抛弃」的预测；识别循环本身就是元认知，把自动反应变成可选反应。', '## 原理

原理：成人浪漫关系重演早期依恋策略（内部工作模型的启动效应），但模型可经「修正性情感经验」更新——可预测的回应、安全的暂停与修复，逐次重写「靠近=安全/冲突=被抛弃」的预测；识别循环本身就是元认知，把自动反应变成可选反应。
依恋风格 焦虑型 回避型 追逃循环 安全基地 安全港湾 习得性安全 anxious avoidant attachment', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attachment_romance',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '依恋风格', '焦虑型', '回避型', '追逃循环', '安全基地', '安全港湾', '习得性安全', 'anxious']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 长期关系维护：从激情爱到伴侣爱与意义共建
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'b08a0095-5521-5195-ac01-af7c82db2872', 'psych_philosophy', 'REFERENCE', '长期关系维护：从激情爱到伴侣爱与意义共建', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '5a6c0558132fb97f7be57595a263cfe0f98e698d4b059596c7751b5e4f93ac62', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_longterm',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["长期关系", "激情爱", "伴侣爱", "吊桥效应", "米开朗基罗现象", "共同意义", "仪式感", "长期关系维护", "companionate love"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_longterm'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'cf7c54af-a2c1-52e5-8eb9-d668a8be610c', 'b08a0095-5521-5195-ac01-af7c82db2872', 'psych_philosophy', '长期关系维护：从激情爱到伴侣爱与意义共建', 'psych_philosophy/rel_longterm.md',
    'text/markdown', '.md', '5a6c0558132fb97f7be57595a263cfe0f98e698d4b059596c7751b5e4f93ac62', decode('2320e995bfe69c9fe585b3e7b3bbe7bbb4e68aa4efbc9ae4bb8ee6bf80e68385e788b1e588b0e4bcb4e4bea3e788b1e4b88ee6848fe4b989e585b1e5bbba0a0ae6bf80e68385e788b1efbc8870617373696f6e617465206c6f7665efbc8ce5a49ae5b7b4e883ba2fe58ebbe794b2e882bee4b88ae885bae7b4a0e9a9b1e58aa8efbc8c362d3234e4b8aae69c88e8a1b0e5878fefbc89e4b88ee4bcb4e4bea3e788b1efbc88636f6d70616e696f6e617465206c6f7665efbc8ce582ace4baa7e7b4a02fe5908ee58fb6e58aa0e58e8be7b4a0e9a9b1e58aa8e79a84e4be9de6818befbc8ce6b7b1e5baa6e5b9b3e99d99efbc89e79a84e8bdace58c96e4b88de698afe788b1e79a84e6b688e5a4b1efbc8ce8808ce698afe7a59ee7bb8fe58c96e5ada6e59fbae7a180e79a84e58887e68da2efbc8854656e6e6f76e3808142617262617368efbc9b48656c656e2046697368657220e79a84e4b889e998b6e6aeb5e7b3bbe7bb9fefbc9a206c757374e2869261747472616374696f6ee286926174746163686d656e74efbc89e380820ae5ae9ee8af81e69c89e69588e79a84e7bbb4e68aa4e69cbae588b6efbc9a0a2d20e696b0e9b29ce4b88ee594a4e98692efbc9a41726f6e20e79a84e7a094e7a9b6e28094e28094e585b1e5908ce58f82e4b88ee696b0e9a296e38081e594a4e98692e680a7e6b4bbe58aa8efbc88e69785e8a18ce38081e696b0e68a80e883bde38081e58692e999a9efbc89e68f90e58d87e585b3e7b3bbe6bba1e6848fe5baa6e4b88ee6bf80e68385efbc88e585b1e4baabe594a4e98692e99499e8afafe5bd92e59ba0e4b8bae5afb9e4bcb4e4bea3e79a84e590b8e5bc95efbc89efbc9b0a2d20e6849fe681a9e4b88ee6aca3e8b58fefbc9ae8a1a8e8bebee6849fe6bf80e68f90e58d87e58f8ce696b9e6bba1e6848fe5baa6efbc88476f72646f6e20e7ad89efbc89efbc9be697a5e5b8b8e3808ce5beaee6aca3e8b58fe3808defbc88e6b3a8e6848fe588b0e5afb9e696b9e5819ae79a84e5b08fe4ba8be5b9b6e8afb4e587baefbc89e698afe4bd8ee68890e69cace9ab98e59b9ee68aa5e8a18ce4b8baefbc9b0a2d20e59b9ee5ba94e3808ce8bf9ee68ea5e8afb7e6b182e3808defbc8862696473efbc8c476f74746d616eefbc89efbc9ae4bcb4e4bea3e58f91e587bae79a84e5beaee5b08fe8bf9ee68ea5e8afb7e6b182efbc88e3808ce79c8be8bf99e4b8aae3808de3808ce8bf87e69da5e3808defbc89e28094e28094e8bdace59091efbc887475726e696e6720746f77617264efbc89e8808ce99d9ee8838ce5afb9efbc887475726e696e672061776179efbc89e7a7afe7b4afe585b3e7b3bbe8b584e69cacefbc9be3808ce688bfe5b18be58886e4baabe3808defbc88736c6964696e6720646f6f72206d6f6d656e7473efbc89e28094e28094e5b08fe4ba8be4b88ae79a84e59b9ee5ba94e586b3e5ae9ae4bab2e5af86e8b5b0e59091efbc9b0a2d20e7b1b3e5bc80e69c97e59fbae7bd97e78eb0e8b1a1efbc8852757362756c74efbc89efbc9ae4bcb4e4bea3e5838fe99b95e5a191e5aeb6e28094e28094e9809ae8bf87e882afe5ae9ae5afb9e696b9e3808ce79086e683b3e887aae68891e3808de79a84e8a1a8e8bebeefbc8ce5b8aee58aa9e5afb9e696b9e68890e4b8bae683b3e68890e4b8bae79a84e4babaefbc9be8a2abe3808ce99b95e5a191e3808de6849fe698afe995bfe69c9fe585b3e7b3bbe6b7b1e5b182e6bba1e8b6b3e79a84e69da5e6ba90efbc9b0a2d20e585b1e5908ce6848fe4b989e4bd93e7b3bbefbc88736861726564206d65616e696e67efbc8c41676e657720e7ad89efbc89efbc9ae585b1e4baabe79a84e4bdbfe591bde38081e4bbaae5bc8fe38081e58f99e4ba8befbc88e5aeb6e5baade4bca0e7bb9fe38081e585b1e5908ce9a1b9e79baee38081e4bbb7e580bce8a782e5afb9e9bd90efbc89e28094e28094e585b3e7b3bbe8b685e8b68ae4b8a4e4babae99c80e6b182e79a84e7acace4b889e789a9efbc9b0a2d20e4bbaae5bc8fe4b88ee88a82e5a58fefbc9ae59bbae5ae9ae79a84e4ba8ce4babae697b6e997b4efbc88e6af8fe591a8e7baa6e4bc9ae5a49cefbc89e38081e7baaae5bfb5e697a5e4bbaae5bc8fe38081e697a5e5b8b8e997aee58099e4bbaae5bc8fefbc88e58886e7a6bb2de9878de8819ae4bbaae5bc8fe79a84e8b4a8e9878fe9a284e6b58be4be9de6818be5ae89e585a8efbc89efbc9b0a2d20e680a7e4b88ee8baabe4bd93e68ea5e8a7a6efbc9ae8a784e5be8be4bab2e5af86e4b88ee585b3e7b3bbe6bba1e6848fe5baa6e4ba92e4b8bae59ba0e69e9cefbc9be99d9ee680a7e8baabe4bd93e68ea5e8a7a6efbc88e68ba5e68ab1e289a5e695b0e7a792e8a7a6e58f91e582ace4baa7e7b4a0efbc89e78bace7ab8be9878de8a681e380820a0ae5ba94e794a8efbc9ae68a8ae3808ce68891e4bbace4b8bae4bb80e4b988e59ca8e4b880e8b5b7e3808de5ae9ae69c9fe9878de58699efbc88e585b3e7b3bbe58f99e4ba8be69bb4e696b0efbc89efbc9be6af8fe591a8e5ae89e68e92e4b880e6aca1e696b0e9a296e585b1e5908ce6b4bbe58aa8efbc9be7bb83e4b9a0e5afb9206269647320e79a84e8bdace59091e59b9ee5ba94efbc9be6af8fe69c88e4b880e6aca1e3808ce585b3e7b3bbe6a380e69fa5e5afb9e8af9de3808defbc9ae4bb80e4b988e5a5bde794a8e38081e4bb80e4b988e8a681e694b9e38081e99c80e8a681e4bb80e4b988e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae995bfe69c9fe585b3e7b3bbe698afe4b8bbe58aa8e7bbb4e68aa4e79a84e7b3bbe7bb9fe8808ce99d9ee887aae58aa8e8bf90e8a18ce79a84e78ab6e68081e28094e28094e6bf80e68385e69c89e7a59ee7bb8fe98082e5ba94efbc88e4b9a0e683afe58c96efbc89efbc8ce99c80e4babae4b8bae6b3a8e585a5e696b0e9b29ce4b88ee594a4e98692efbc9be7a7afe69e81e4ba92e58aa8e4b88ee6b688e69e81e4ba92e58aa8e79a84e6af94e4be8befbc88353a31efbc89e4b88ee4bfaee5a48de8b4a8e9878fe586b3e5ae9ae7b3bbe7bb9fe7a8b3e5ae9ae680a7efbc9be585b1e5908ce6848fe4b989e68f90e4be9be8b685e8b68ae697a5e5b8b8e691a9e693a6e79a84e3808ce4b8bae4bb80e4b988e3808defbc8ce698afe585b3e7b3bbe99fa7e680a7e79a84e6848fe4b989e69da5e6ba90e380820a', 'hex'),
    2340, 934,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_longterm'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '2c2896f1-38bb-5d2f-8dc2-9ae9cba3d67a', 'cf7c54af-a2c1-52e5-8eb9-d668a8be610c', 'b08a0095-5521-5195-ac01-af7c82db2872', 'psych_philosophy', 0, '情感/亲密关系·长期关系维护：从激情爱到伴侣爱与意义共建',
    NULL, NULL, 0, 814,
    '# 长期关系维护：从激情爱到伴侣爱与意义共建

激情爱（passionate love，多巴胺/去甲肾上腺素驱动，6-24个月衰减）与伴侣爱（companionate love，催产素/后叶加压素驱动的依恋，深度平静）的转化不是爱的消失，而是神经化学基础的切换（Tennov、Barbash；Helen Fisher 的三阶段系统： lust→attraction→attachment）。
实证有效的维护机制：
- 新鲜与唤醒：Aron 的研究——共同参与新颖、唤醒性活动（旅行、新技能、冒险）提升关系满意度与激情（共享唤醒错误归因为对伴侣的吸引）；
- 感恩与欣赏：表达感激提升双方满意度（Gordon 等）；日常「微欣赏」（注意到对方做的小事并说出）是低成本高回报行为；
- 回应「连接请求」（bids，Gottman）：伴侣发出的微小连接请求（「看这个」「过来」）——转向（turning toward）而非背对（turning away）积累关系资本；「房屋分享」（sliding door moments）——小事上的回应决定亲密走向；
- 米开朗基罗现象（Rusbult）：伴侣像雕塑家——通过肯定对方「理想自我」的表达，帮助对方成为想成为的人；被「雕塑」感是长期关系深层满足的来源；
- 共同意义体系（shared meaning，Agnew 等）：共享的使命、仪式、叙事（家庭传统、共同项目、价值观对齐）——关系超越两人需求的第三物；
- 仪式与节奏：固定的二人时间（每周约会夜）、纪念日仪式、日常问候仪式（分离-重聚仪式的质量预测依恋安全）；
- 性与身体接触：规律亲密与关系满意度互为因果；非性身体接触（拥抱≥数秒触发催产素）独立重要。

应用：把「我们为什么在一起」定期重写（关系叙事更新）；每周安排一次新颖共同活动；练习对 bids 的转向回应；每月一次「关系检查对话」：什么好用、什么要改、需要什么。', '# 长期关系维护：从激情爱到伴侣爱与意义共建

激情爱（passionate love，多巴胺/去甲肾上腺素驱动，6-24个月衰减）与伴侣爱（companionate love，催产素/后叶加压素驱动的依恋，深度平静）的转化不是爱的消失，而是神经化学基础的切换（Tennov、Barbash；Helen Fisher 的三阶段系统： lust→attraction→attachment）。
实证有效的维护机制：
- 新鲜与唤醒：Aron 的研究——共同参与新颖、唤醒性活动（旅行、新技能、冒险）提升关系满意度与激情（共享唤醒错误归因为对伴侣的吸引）；
- 感恩与欣赏：表达感激提升双方满意度（Gordon 等）；日常「微欣赏」（注意到对方做的小事并说出）是低成本高回报行为；
- 回应「连接请求」（bids，Gottman）：伴侣发出的微小连接请求（「看这个」「过来」）——转向（turning toward）而非背对（turning away）积累关系资本；「房屋分享」（sliding door moments）——小事上的回应决定亲密走向；
- 米开朗基罗现象（Rusbult）：伴侣像雕塑家——通过肯定对方「理想自我」的表达，帮助对方成为想成为的人；被「雕塑」感是长期关系深层满足的来源；
- 共同意义体系（shared meaning，Agnew 等）：共享的使命、仪式、叙事（家庭传统、共同项目、价值观对齐）——关系超越两人需求的第三物；
- 仪式与节奏：固定的二人时间（每周约会夜）、纪念日仪式、日常问候仪式（分离-重聚仪式的质量预测依恋安全）；
- 性与身体接触：规律亲密与关系满意度互为因果；非性身体接触（拥抱≥数秒触发催产素）独立重要。

应用：把「我们为什么在一起」定期重写（关系叙事更新）；每周安排一次新颖共同活动；练习对 bids 的转向回应；每月一次「关系检查对话」：什么好用、什么要改、需要什么。
长期关系 激情爱 伴侣爱 吊桥效应 米开朗基罗现象 共同意义 仪式感 长期关系维护 companionate love', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_longterm',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '长期关系', '激情爱', '伴侣爱', '吊桥效应', '米开朗基罗现象', '共同意义', '仪式感', '长期关系维护']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '19a84785-858f-5b47-bbab-29e22aad83b7', 'cf7c54af-a2c1-52e5-8eb9-d668a8be610c', 'b08a0095-5521-5195-ac01-af7c82db2872', 'psych_philosophy', 1, '原理',
    NULL, NULL, 816, 934,
    '## 原理

原理：长期关系是主动维护的系统而非自动运行的状态——激情有神经适应（习惯化），需人为注入新鲜与唤醒；积极互动与消极互动的比例（5:1）与修复质量决定系统稳定性；共同意义提供超越日常摩擦的「为什么」，是关系韧性的意义来源。', '## 原理

原理：长期关系是主动维护的系统而非自动运行的状态——激情有神经适应（习惯化），需人为注入新鲜与唤醒；积极互动与消极互动的比例（5:1）与修复质量决定系统稳定性；共同意义提供超越日常摩擦的「为什么」，是关系韧性的意义来源。
长期关系 激情爱 伴侣爱 吊桥效应 米开朗基罗现象 共同意义 仪式感 长期关系维护 companionate love', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_longterm',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '长期关系', '激情爱', '伴侣爱', '吊桥效应', '米开朗基罗现象', '共同意义', '仪式感', '长期关系维护']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 情感/亲密关系 · 吸引力心理学： proximity、相似性与唤醒错误归因
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'b4b55809-292b-53ba-ad5c-f845ba4ad1b4', 'psych_philosophy', 'REFERENCE', '吸引力心理学： proximity、相似性与唤醒错误归因', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "relationships", "category_label": "情感/亲密关系"}'::jsonb,
    '93e05bb6d07b5a6fac398ca297a83dc3cb293889ffc7f279a063e7c439f0ef95', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attraction',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "relationships", "category_label": "情感/亲密关系", "keywords": ["吸引力", "接近效应", "曝光效应", "相似性", "吊桥效应", "唤醒错误归因", "缺失效应", "完形", "mere exposure", "misattribution of arousal"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::rel_attraction'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'a1235528-ef5b-501f-a94b-6572f2ed1a1b', 'b4b55809-292b-53ba-ad5c-f845ba4ad1b4', 'psych_philosophy', '吸引力心理学： proximity、相似性与唤醒错误归因', 'psych_philosophy/rel_attraction.md',
    'text/markdown', '.md', '93e05bb6d07b5a6fac398ca297a83dc3cb293889ffc7f279a063e7c439f0ef95', decode('2320e590b8e5bc95e58a9be5bf83e79086e5ada6efbc9a2070726f78696d697479e38081e79bb8e4bcbce680a7e4b88ee594a4e98692e99499e8afafe5bd92e59ba00a0ae5ae9ee9aa8ce7a4bee4bc9ae5bf83e79086e5ada6e5afb9e3808ce5969ce6aca2e8b081e3808de79a84e7a8b3e5ae9ae58f91e78eb0efbc9a0a2d20e68ea5e8bf91e69588e5ba94efbc8870726f78696d697479efbc89e4b88ee69b9de58589e69588e5ba94efbc886d657265206578706f73757265efbc8c5a616a6f6e63efbc89efbc9ae789a9e790862fe58a9fe883bde4b88ae79a84e68ea5e8bf91e4b88ee9878de5a48de68ea5e8a7a6e68f90e58d87e5969ce6aca2e28094e28094e58d95e7baafe69b9de58589e58db3e58fafe5a29ee58aa0e5a5bde6849fefbc88e5afb9e696b0e5bc82e588bae6bf80e79a84e5889de5a78be8b49fe99da2e99a8fe9878de5a48de8bdace4b8bae6ada3e99da2efbc89efbc9b0a2d20e79bb8e4bcbce680a7efbc9ae68081e5baa6e38081e4bbb7e580bce8a782e38081e8838ce699afe79bb8e4bcbce9a284e6b58be590b8e5bc95efbc88e3808ce79bb8e4bcbc2de590b8e5bc95e3808de8bf9ce5bcbae4ba8ee3808ce5afb9e7ab8be590b8e5bc95e3808de79a84e6b581e8a18ce99499e8a789efbc89efbc9be79bb8e4bcbce5b8a6e69da5e9aa8ce8af81e6849fe28094e28094e5afb9e696b9e8aea4e5908ce887aae5b7b1e79a84e4b896e7958ce8a782e58db3e7a1aee8aea4e887aae68891efbc9b0a2d20e4ba92e683a0e680a7e5969ce6aca2efbc9ae79fa5e98193e5afb9e696b9e5969ce6aca2e887aae5b7b1e4bc9ae68f90e58d87e887aae5b7b1e79a84e5969ce6aca2efbc88e999a4e99d9ee6849fe588b0e8a2abe6938de7bab5e68896e58e8be58a9befbc89efbc9b0a2d20e8baabe4bd93e590b8e5bc95e58a9be4b88e2068616c6f20656666656374efbc88e58589e78eafe69588e5ba94efbc89efbc9ae3808ce7be8ee58db3e5a5bde3808de588bbe69dbfe28094e28094e69c89e590b8e5bc95e58a9be88085e8a2abe58187e5ae9ae69bb4e7a4bee4baa4e38081e69bb4e59684e889afefbc9b0a2d20e594a4e98692e79a84e99499e8afafe5bd92e59ba0efbc88447574746f6e20262041726f6e20e5908ae6a1a5e5ae9ee9aa8cefbc8c31393734efbc89efbc9ae59ca8e58db1e999a9e5908ae6a1a5e4b88ae58f97e8af95e794b7e680a7e68a8ae7949fe79086e594a4e98692efbc88e5bf83e8b7b3e58aa0e9809fefbc89e99499e8afafe5bd92e59ba0e4b8bae5afb9e7be8ee4b8bde5a5b3e680a7e7a094e7a9b6e88085e79a84e590b8e5bc95efbc8ce5908ee7bbade88194e7b3bbe8a18ce4b8bae69bb4e5a49ae28094e28094e68385e7bbaae79a84e4b8a4e59ba0e7b4a0e79086e8aebae59ca8e590b8e5bc95e4b88ae79a84e5ba94e794a8efbc9be3808ce5908ae6a1a5e69588e5ba94e3808defbc9ae68190e683a72fe585b4e5a58b2fe8bf90e58aa8e5908ee79a84e79bb8e98187e69bb4e69893e8a2abe4bd93e9aa8ce4b8bae5bf83e58aa8efbc9b0a2d20e7bcbae5a4b1e69588e5ba94e4b88ee5ae8ce5bda2efbc88e998bfe4bca6e6a3aeefbc89efbc9ae8b68ae5be97e4b88de588b0e8b68ae683b3e8a681e983a8e58886e59ba0e4b8bae3808ce69caae5ae8ce68890e4ba8be4bbb6e3808de79a84e8aea4e79fa5e5bca0e58a9befbc88e894a1e6a0bce5b0bce5858be69588e5ba94e5908ce6ba90efbc89efbc9be4bd86e6b3a8e6848fe997b4e6ad87e680a7e5bcbae58c96efbc88e58fafe58f98e5a596e58ab1efbc89e5bda2e68890e79a84e5bcbae4b9a0e683afe58c96e28094e28094e3808ce5bfbde586b7e5bfbde783ade3808de588b6e980a0e68890e798bee5bc8fe4be9de6818be8808ce99d9ee581a5e5bab7e590b8e5bc95efbc9b0a2d20e7bd97e5af86e6aca7e4b88ee69cb1e4b8bde58fb6e69588e5ba94efbc9ae5a496e983a8e998bbe68ca0e5a29ee58aa0e590b8e5bc95efbc88e5bf83e79086e98086e58f8d2be594a4e98692e694bee5a4a7efbc89efbc8ce4bd86e995bfe69c9fe585b1e5908ce5858be69c8de998bbe58a9be79a84e585b3e7b3bbe69caae5bf85e69bb4e7a8b3e28094e28094e998bbe58a9be4b8bbe8a681e694bee5a4a7e79fade69c9fe380820a0ae5ba94e794a8efbc9ae5889be980a0e3808ce9878de5a48d2be7a7afe69e81e3808de79a84e68ea5e8a7a6e59cbae699afefbc88e585b1e5908ce8afbee7a88be38081e59bbae5ae9ae6b4bbe58aa8efbc89efbc9be5889de6aca1e8a781e99da2e5ae89e68e92e594a4e98692e680a7e6b4bbe58aa8efbc88e8bf90e58aa8e38081e696b0e5a587e78eafe5a283efbc89efbc9be8af86e588abe3808ce5bf83e58aa8e6849fe3808de9878ce594a4e98692e5bd92e59ba0e68890e58886efbc8ce981bfe5858de68a8ae784a6e899912fe4b88de7a1aee5ae9ae8afafe8afbbe4b8bae6b7b1e68385efbc9be5afb9e3808ce5bfbde586b7e5bfbde783ade3808de4bf9de68c81e8ada6e8a789e28094e28094e982a3e698afe5bcbae58c96e7a88be5ba8fefbc8ce4b88de698afe788b1e6848fe79a84e6b3a2e58aa8e8a1a8e8bebee380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae590b8e5bc95e58a9be698afe68385e5a283e7babfe7b4a2c397e7949fe79086e594a4e98692c397e8aea4e79fa5e8a7a3e9878ae79a84e88194e59088e587bde695b0efbc9be594a4e98692e585b7e69c89e5bd92e59ba0e58fafe5a191e680a7efbc88e5908ce4b880e5bf83e8b7b3e58fafe8a7a3e9878ae4b8bae5bf83e58aa8e68896e68190e683a7efbc89efbc8ce8aea4e79fa5e6a087e7adbee586b3e5ae9ae4bd93e9aa8ce680a7e8b4a8efbc9be7869fe68289e5baa6e9998de4bd8ee4b88de7a1aee5ae9ae680a7efbc88e5ae89e585a8e4bfa1e58fb7efbc89efbc8ce79bb8e4bcbce680a7e9998de4bd8ee9aa8ce8af81e68890e69cace28094e28094e4b8a4e88085e983bde698afe8bf9be58c96e4b88ae79a84e3808ce4bd8ee9a38ee999a9e9ab98e694b6e79b8ae3808de4bfa1e58fb7e380820a', 'hex'),
    2241, 821,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attraction'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '18d1228e-552f-5a25-8296-a1f2a2457919', 'a1235528-ef5b-501f-a94b-6572f2ed1a1b', 'b4b55809-292b-53ba-ad5c-f845ba4ad1b4', 'psych_philosophy', 0, '情感/亲密关系·吸引力心理学： proximity、相似性与唤醒错误归因',
    NULL, NULL, 0, 702,
    '# 吸引力心理学： proximity、相似性与唤醒错误归因

实验社会心理学对「喜欢谁」的稳定发现：
- 接近效应（proximity）与曝光效应（mere exposure，Zajonc）：物理/功能上的接近与重复接触提升喜欢——单纯曝光即可增加好感（对新异刺激的初始负面随重复转为正面）；
- 相似性：态度、价值观、背景相似预测吸引（「相似-吸引」远强于「对立吸引」的流行错觉）；相似带来验证感——对方认同自己的世界观即确认自我；
- 互惠性喜欢：知道对方喜欢自己会提升自己的喜欢（除非感到被操纵或压力）；
- 身体吸引力与 halo effect（光环效应）：「美即好」刻板——有吸引力者被假定更社交、更善良；
- 唤醒的错误归因（Dutton & Aron 吊桥实验，1974）：在危险吊桥上受试男性把生理唤醒（心跳加速）错误归因为对美丽女性研究者的吸引，后续联系行为更多——情绪的两因素理论在吸引上的应用；「吊桥效应」：恐惧/兴奋/运动后的相遇更易被体验为心动；
- 缺失效应与完形（阿伦森）：越得不到越想要部分因为「未完成事件」的认知张力（蔡格尼克效应同源）；但注意间歇性强化（可变奖励）形成的强习惯化——「忽冷忽热」制造成瘾式依恋而非健康吸引；
- 罗密欧与朱丽叶效应：外部阻挠增加吸引（心理逆反+唤醒放大），但长期共同克服阻力的关系未必更稳——阻力主要放大短期。

应用：创造「重复+积极」的接触场景（共同课程、固定活动）；初次见面安排唤醒性活动（运动、新奇环境）；识别「心动感」里唤醒归因成分，避免把焦虑/不确定误读为深情；对「忽冷忽热」保持警觉——那是强化程序，不是爱意的波动表达。', '# 吸引力心理学： proximity、相似性与唤醒错误归因

实验社会心理学对「喜欢谁」的稳定发现：
- 接近效应（proximity）与曝光效应（mere exposure，Zajonc）：物理/功能上的接近与重复接触提升喜欢——单纯曝光即可增加好感（对新异刺激的初始负面随重复转为正面）；
- 相似性：态度、价值观、背景相似预测吸引（「相似-吸引」远强于「对立吸引」的流行错觉）；相似带来验证感——对方认同自己的世界观即确认自我；
- 互惠性喜欢：知道对方喜欢自己会提升自己的喜欢（除非感到被操纵或压力）；
- 身体吸引力与 halo effect（光环效应）：「美即好」刻板——有吸引力者被假定更社交、更善良；
- 唤醒的错误归因（Dutton & Aron 吊桥实验，1974）：在危险吊桥上受试男性把生理唤醒（心跳加速）错误归因为对美丽女性研究者的吸引，后续联系行为更多——情绪的两因素理论在吸引上的应用；「吊桥效应」：恐惧/兴奋/运动后的相遇更易被体验为心动；
- 缺失效应与完形（阿伦森）：越得不到越想要部分因为「未完成事件」的认知张力（蔡格尼克效应同源）；但注意间歇性强化（可变奖励）形成的强习惯化——「忽冷忽热」制造成瘾式依恋而非健康吸引；
- 罗密欧与朱丽叶效应：外部阻挠增加吸引（心理逆反+唤醒放大），但长期共同克服阻力的关系未必更稳——阻力主要放大短期。

应用：创造「重复+积极」的接触场景（共同课程、固定活动）；初次见面安排唤醒性活动（运动、新奇环境）；识别「心动感」里唤醒归因成分，避免把焦虑/不确定误读为深情；对「忽冷忽热」保持警觉——那是强化程序，不是爱意的波动表达。
吸引力 接近效应 曝光效应 相似性 吊桥效应 唤醒错误归因 缺失效应 完形 mere exposure misattribution of arousal', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attraction',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '吸引力', '接近效应', '曝光效应', '相似性', '吊桥效应', '唤醒错误归因', '缺失效应', '完形']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '1ee53bc0-87af-51ec-b497-cb5d50baf80e', 'a1235528-ef5b-501f-a94b-6572f2ed1a1b', 'b4b55809-292b-53ba-ad5c-f845ba4ad1b4', 'psych_philosophy', 1, '原理',
    NULL, NULL, 704, 821,
    '## 原理

原理：吸引力是情境线索×生理唤醒×认知解释的联合函数；唤醒具有归因可塑性（同一心跳可解释为心动或恐惧），认知标签决定体验性质；熟悉度降低不确定性（安全信号），相似性降低验证成本——两者都是进化上的「低风险高收益」信号。', '## 原理

原理：吸引力是情境线索×生理唤醒×认知解释的联合函数；唤醒具有归因可塑性（同一心跳可解释为心动或恐惧），认知标签决定体验性质；熟悉度降低不确定性（安全信号），相似性降低验证成本——两者都是进化上的「低风险高收益」信号。
吸引力 接近效应 曝光效应 相似性 吊桥效应 唤醒错误归因 缺失效应 完形 mere exposure misattribution of arousal', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#rel_attraction',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:relationships', 'category_label:情感/亲密关系', '吸引力', '接近效应', '曝光效应', '相似性', '吊桥效应', '唤醒错误归因', '缺失效应', '完形']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 非暴力沟通：观察、感受、需要、请求四步
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '1bf4ef08-366a-565b-b61f-290c66913efa', 'psych_philosophy', 'REFERENCE', '非暴力沟通：观察、感受、需要、请求四步', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    'd6dd9f1af2799b248148f00e3bdf61ac8ba26a73abc11f091f7f411919713f10', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_nvc',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["非暴力沟通", "NVC", "马歇尔卢森堡", "观察", "感受", "需要", "请求", "评价", "NVC四步", "Nonviolent Communication"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_nvc'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '8bb97232-c5fe-55e2-a195-95bbe9ef5a12', '1bf4ef08-366a-565b-b61f-290c66913efa', 'psych_philosophy', '非暴力沟通：观察、感受、需要、请求四步', 'psych_philosophy/comm_nvc.md',
    'text/markdown', '.md', 'd6dd9f1af2799b248148f00e3bdf61ac8ba26a73abc11f091f7f411919713f10', decode('2320e99d9ee69ab4e58a9be6b29fe9809aefbc9ae8a782e5af9fe38081e6849fe58f97e38081e99c80e8a681e38081e8afb7e6b182e59b9be6ada50a0ae9a9ace6ad87e5b094c2b7e58da2e6a3aee5a0a1e3808ae99d9ee69ab4e58a9be6b29fe9809ae3808befbc884e5643efbc89efbc9ae586b2e7aa81e58d87e7baa7e5b8b8e59ba0e8afade8a880e4b8ade79a84e98193e5beb7e8af84e588a4e38081e6af94e8be83e38081e59b9ee981bfe8b4a3e4bbbbe4b88ee5bcbae588b6e8a681e6b182e38082e59b9be6ada5e6a8a1e59e8befbc9a0a312e20e8a782e5af9fefbc886f62736572766174696f6eefbc89efbc9ae5aea2e8a782e68f8fe8bfb0e58f91e7949fe4ba86e4bb80e4b988efbc8ce5838fe69184e5838fe69cbae4b880e6a0b7e28094e28094e3808ce4bda0e8bf99e591a8e4b889e6aca1e8b685e8bf873131e782b9e59b9ee5aeb6e3808de8808ce99d9ee3808ce4bda0e6a0b9e69cace4b88de5aeb6e3808defbc9be58cbae58886e8a782e5af9fe4b88ee8af84e4bbb7efbc88e3808ce8bf9fe588b0e3808de3808ce8afb4e8af9de99abee590ace3808de5b7b2e698afe8af84e4bbb7efbc89efbc9b0a322e20e6849fe58f97efbc886665656c696e67efbc89efbc9ae8a1a8e8bebee887aae5b7b1e79a84e6849fe58f97e4b88ee8baabe4bd93e78ab6e68081e28094e28094e3808ce68891e69c89e782b9e5a4b1e890bde5928ce68b85e5bf83e3808de8808ce99d9ee3808ce68891e8a789e5be97e4bda0e4b88de9878de8a786e68891e3808defbc88e3808ce68891e8a789e5be97e8a2abe5bfbde8a786e3808de698afe683b3e6b3952fe5afb9e4bb96e4babae8a18ce4b8bae79a84e8a7a3e9878aefbc8ce4b88de698afe6849fe58f97efbc89efbc9b0a332e20e99c80e8a681efbc886e656564efbc89efbc9ae8afb4e587bae6849fe58f97e8838ce5908ee79a84e99c80e8a6812fe4bbb7e580bce28094e28094e3808ce59ba0e4b8bae68891e99c80e8a681e5ae89e585a8e6849fe4b88ee68891e4bbace79a84e8bf9ee68ea5e3808defbc9b4e5643e6a0b8e5bf83e58187e8aebeefbc9ae6849fe58f97e794b1e99c80e8a681e4baa7e7949fefbc8ce99c80e8a681e698afe8b7a8e69687e58c96e585b1e4baabe79a84efbc88e5ae89e585a8e38081e5b08ae9878de38081e887aae4b8bbe38081e8bf9ee68ea5e38081e6848fe4b989efbc89efbc9b0a342e20e8afb7e6b182efbc8872657175657374efbc89efbc9ae585b7e4bd93e38081e58fafe8a18ce38081e6ada3e59091e79a84e8a18ce58aa8e8afb7e6b182e28094e28094e3808ce4bda0e4bba5e5908ee883bde4b88de883bde59ca83130e782b9e5898de5918ae8af89e68891e6999ae5bd92efbc9fe3808de8808ce99d9ee3808ce4bda0e4bba5e5908ee883bde4b88de883bde99da0e8b0b1e782b9e3808defbc9be8afb7e6b1827673e8a681e6b182efbc9ae5afb9e696b9e68b92e7bb9de697b6e4b88de683a9e7bd9ae38081e4b88de58d87e7baa7efbc8ce6898de698afe8afb7e6b182e380820ae580bee590ace78988e5908ce6a0b7e59b9be6ada5efbc9ae590ace588b0e5afb9e696b9e5908ee58f8de9a688e3808ce4bda0e8a782e5af9fe588b058efbc8ce6849fe588b059efbc8ce59ba0e4b8bae4bda0e99c80e8a6815aefbc8ce4bda0e698afe683b3e8a68157e59097efbc9fe3808de28094e28094e7a1aee8aea4e8808ce99d9ee78c9ce6b58be380820ae8af9ae5ae9ee8a1a8e8bebeefbc88e7acace4ba94e7bbb4e5baa6efbc89efbc9ae8a1a8e8bebee79c9fe5ae9ee6849fe58f97e8808ce4b88de8af84e588a4e887aae5b7b1e68896e4bb96e4babae28094e28094e3808ce5a4b1e69c9be38081e5aeb3e68095e3808de8af9ae5ae9ee8afb4e587baefbc8ce981bfe5858de3808ce58187e8a385e5aea2e8a782e3808de68896e3808ce68385e7bbaae78886e58f91e3808de4b8a4e4b8aae69e81e7abafe380820a0ae5ba94e794a8efbc9ae68a8ae3808ce4bda0e680bbe698af2fe4bda0e4bb8ee4b88de3808de5bc80e5a4b4e79a84e58fa5e5ad90e9878de58699e4b8bae3808ce68891e79c8be588b058efbc88e58fafe695b0e4ba8be5ae9eefbc89efbc8ce68891e6849fe588b059efbc8ce59ba0e4b8bae68891e99c80e8a6815aefbc8ce4bda0e58fafe4bba557e59097e3808defbc9be5afb9e696b9e998b2e5bea1e697b6e98080e59b9ee7acace4b880e6ada5efbc88e9878de696b0e7a1aee8aea4e8a782e5af9fe698afe590a6e4ba8be5ae9eefbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae68c87e8b4a3e8a7a6e58f91e998b2e5bea1efbc88e5a881e88381e887aae68891e5bda2e8b1a1efbc89efbc8c4e5643e68a8ae4bfa1e681afe7bb93e69e84e694b9e4b8bae3808ce4ba8be5ae9ee28692e58685e59ca8e78ab6e68081e28692e99c80e8a681e28692e8afb7e6b182e3808defbc8ce8aea9e68ea5e694b6e696b9e697a0e99c80e5afb9e68a97e4babae6a0bce58db3e58fafe5a484e79086e58685e5aeb9efbc9be3808ce99c80e8a681e3808de698afe6b7b1e5b182e5bc95e6938ee28094e28094e5908ce4b880e8a18ce4b8bae59ca8e4b88de5908ce99c80e8a681e4b88be4baa7e7949fe4b88de5908ce6849fe58f97efbc8ce5ae9ae4bd8de99c80e8a681e58db3e5ae9ae4bd8de8b083e8a7a3e696b9e6a188efbc9be8afb7e6b182e79a84e585b7e4bd93e680a7e9998de4bd8ee689a7e8a18ce691a9e693a6efbc88e6a8a1e7b38ae8afb7e6b1823de68eb7e9aab0e5ad90efbc89e380820a', 'hex'),
    2043, 740,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_nvc'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '646264e8-ce30-57ed-9125-7868d2898945', '8bb97232-c5fe-55e2-a195-95bbe9ef5a12', '1bf4ef08-366a-565b-b61f-290c66913efa', 'psych_philosophy', 0, '沟通·非暴力沟通：观察、感受、需要、请求四步',
    NULL, NULL, 0, 606,
    '# 非暴力沟通：观察、感受、需要、请求四步

马歇尔·卢森堡《非暴力沟通》（NVC）：冲突升级常因语言中的道德评判、比较、回避责任与强制要求。四步模型：
1. 观察（observation）：客观描述发生了什么，像摄像机一样——「你这周三次超过11点回家」而非「你根本不家」；区分观察与评价（「迟到」「说话难听」已是评价）；
2. 感受（feeling）：表达自己的感受与身体状态——「我有点失落和担心」而非「我觉得你不重视我」（「我觉得被忽视」是想法/对他人行为的解释，不是感受）；
3. 需要（need）：说出感受背后的需要/价值——「因为我需要安全感与我们的连接」；NVC核心假设：感受由需要产生，需要是跨文化共享的（安全、尊重、自主、连接、意义）；
4. 请求（request）：具体、可行、正向的行动请求——「你以后能不能在10点前告诉我晚归？」而非「你以后能不能靠谱点」；请求vs要求：对方拒绝时不惩罚、不升级，才是请求。
倾听版同样四步：听到对方后反馈「你观察到X，感到Y，因为你需要Z，你是想要W吗？」——确认而非猜测。
诚实表达（第五维度）：表达真实感受而不评判自己或他人——「失望、害怕」诚实说出，避免「假装客观」或「情绪爆发」两个极端。

应用：把「你总是/你从不」开头的句子重写为「我看到X（可数事实），我感到Y，因为我需要Z，你可以W吗」；对方防御时退回第一步（重新确认观察是否事实）。', '# 非暴力沟通：观察、感受、需要、请求四步

马歇尔·卢森堡《非暴力沟通》（NVC）：冲突升级常因语言中的道德评判、比较、回避责任与强制要求。四步模型：
1. 观察（observation）：客观描述发生了什么，像摄像机一样——「你这周三次超过11点回家」而非「你根本不家」；区分观察与评价（「迟到」「说话难听」已是评价）；
2. 感受（feeling）：表达自己的感受与身体状态——「我有点失落和担心」而非「我觉得你不重视我」（「我觉得被忽视」是想法/对他人行为的解释，不是感受）；
3. 需要（need）：说出感受背后的需要/价值——「因为我需要安全感与我们的连接」；NVC核心假设：感受由需要产生，需要是跨文化共享的（安全、尊重、自主、连接、意义）；
4. 请求（request）：具体、可行、正向的行动请求——「你以后能不能在10点前告诉我晚归？」而非「你以后能不能靠谱点」；请求vs要求：对方拒绝时不惩罚、不升级，才是请求。
倾听版同样四步：听到对方后反馈「你观察到X，感到Y，因为你需要Z，你是想要W吗？」——确认而非猜测。
诚实表达（第五维度）：表达真实感受而不评判自己或他人——「失望、害怕」诚实说出，避免「假装客观」或「情绪爆发」两个极端。

应用：把「你总是/你从不」开头的句子重写为「我看到X（可数事实），我感到Y，因为我需要Z，你可以W吗」；对方防御时退回第一步（重新确认观察是否事实）。
非暴力沟通 NVC 马歇尔卢森堡 观察 感受 需要 请求 评价 NVC四步 Nonviolent Communication', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_nvc',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '非暴力沟通', 'NVC', '马歇尔卢森堡', '观察', '感受', '需要', '请求', '评价']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '2e273531-1f8c-570e-898a-075ee9b596a5', '8bb97232-c5fe-55e2-a195-95bbe9ef5a12', '1bf4ef08-366a-565b-b61f-290c66913efa', 'psych_philosophy', 1, '原理',
    NULL, NULL, 608, 740,
    '## 原理

原理：指责触发防御（威胁自我形象），NVC把信息结构改为「事实→内在状态→需要→请求」，让接收方无需对抗人格即可处理内容；「需要」是深层引擎——同一行为在不同需要下产生不同感受，定位需要即定位调解方案；请求的具体性降低执行摩擦（模糊请求=掷骰子）。', '## 原理

原理：指责触发防御（威胁自我形象），NVC把信息结构改为「事实→内在状态→需要→请求」，让接收方无需对抗人格即可处理内容；「需要」是深层引擎——同一行为在不同需要下产生不同感受，定位需要即定位调解方案；请求的具体性降低执行摩擦（模糊请求=掷骰子）。
非暴力沟通 NVC 马歇尔卢森堡 观察 感受 需要 请求 评价 NVC四步 Nonviolent Communication', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_nvc',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '非暴力沟通', 'NVC', '马歇尔卢森堡', '观察', '感受', '需要', '请求', '评价']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 积极倾听：层次、复述与开放式提问
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '90357d58-a866-5ddd-b2d5-b55ca63b5fd7', 'psych_philosophy', 'REFERENCE', '积极倾听：层次、复述与开放式提问', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    '397934e2e07341b16691d9eb19410d9e2800053662f666046854e08d5f3a96dd', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_listening',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["倾听", "积极倾听", "复述", "反映式倾听", "开放式提问", "卡尔罗杰斯", "同理心倾听", "active listening"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_listening'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'cb6cca5f-d086-5dd5-8594-00fe61617c97', '90357d58-a866-5ddd-b2d5-b55ca63b5fd7', 'psych_philosophy', '积极倾听：层次、复述与开放式提问', 'psych_philosophy/comm_listening.md',
    'text/markdown', '.md', '397934e2e07341b16691d9eb19410d9e2800053662f666046854e08d5f3a96dd', decode('2320e7a7afe69e81e580bee590acefbc9ae5b182e6aca1e38081e5a48de8bfb0e4b88ee5bc80e694bee5bc8fe68f90e997ae0a0ae580bee590ace79a84e5b182e6aca1efbc88e4bb8ee4bd8ee588b0e9ab98efbc89efbc9a0a312e20e590ace8808ce4b88de997bbefbc9b322e20e8999ae5ba94efbc88e3808ce597afe597afe3808de4bd86e79c8be6898be69cbaefbc89efbc9b332e20e98089e68ba9e680a7e580bee590acefbc88e58faae590ace588b0e887aae5b7b1e683b3e590ace79a84efbc89efbc9b342e20e4b893e6b3a8e580bee590acefbc88e585a8e7a59ee8b4afe6b3a8e4bd86e4bb8de59ca8e887aae5b7b1e6a186e69eb6efbc89efbc9b352e20e5908ce79086e5bf83e580bee590acefbc88e8bf9be585a5e5afb9e696b9e58f82e88083e6a186e69eb6efbc8ce590ace588b0e68385e6849fe4b88ee6848fe4b989efbc89e380820ae6a0b8e5bf83e68a80e69cafefbc9a0a2d20e5a48de8bfb02f70617261706872617365efbc9ae794a8e887aae5b7b1e79a84e8af9de9878de8bfb0e58685e5aeb9e28094e28094e3808ce4bda0e79a84e6848fe6809de698afe280a6e280a6e68891e79086e8a7a3e5afb9e59097efbc9fe3808defbc9be7a1aee8aea4e8808ce99d9ee9878de5a48de5ad97e99da2efbc9b0a2d20e58f8de698a0e68385e6849fefbc887265666c656374696f6e206f66206665656c696e67efbc89efbc9ae591bde5908de5afb9e696b9e68385e7bbaae28094e28094e3808ce590ace8b5b7e69da5e4bda0e5be88e5a794e5b1882fe6b2aee4b8a7e3808defbc9be8a2abe591bde5908de58db3e8a2abe79c8be8a781efbc88616666656374206c6162656c696e6720e69cace8baabe9998de4bd8ee68385e7bbaae5bcbae5baa6efbc89efbc9b0a2d20e5bc80e694bee5bc8fe68f90e997aeefbc9ae4bba5e4bb80e4b9882fe5a682e4bd952fe4b8bae4bb80e4b988e5b195e5bc80efbc8ce981bfe5858de698af2fe590a6efbc9be3808ce5bd93e697b6e698afe4bb80e4b988e8aea9e4bda0e586b3e5ae9ae280a6e280a6e3808defbc9b0a2d20e6be84e6b885e4b88ee8bfbde997aeefbc9ae3808ce4bda0e8afb4e3808ee680bbe698afe3808fefbc8ce883bde4b8bee4b8aae69c80e8bf91e79a84e4be8be5ad90e59097efbc9fe3808defbc9b0a2d20e680bbe7bb93e4b88ee9959ce5838fefbc9ae995bfe5afb9e8af9de6aeb5e890bde680a7e680bbe7bb93efbc8ce7a1aee8aea4e79086e8a7a3e4b880e887b4efbc9b0a2d20e6b289e9bb98e79a84e8bf90e794a8efbc9ae5819ce9a1bfe7bb99e5afb9e696b9e99da2e7a9bae997b4efbc8ce4b88de68993e696adefbc9de5b08ae9878defbc9b0a2d20e8baabe4bd93e4b88ee6b3a8e6848fe58a9be4bfa1e58fb7efbc9ae79cbce7a59ee68ea5e8a7a6e38081e8baabe4bd93e69c9de59091e38081e694bee4b88be6898be69cbae28094e28094e580bee590ace4b880e58d8ae698afe6b3a8e6848fe58a9be5a7bfe68081e380820ae580bee590ace7a681e5bf8cefbc9a0a2d20e68aa2e69585e4ba8befbc88e3808ce68891e4b99fe698afe280a6e280a6e68891e4b88ae6aca1e69bb4e683a8e3808defbc89e28094e28094e68a8ae784a6e782b9e4bb8ee5afb9e696b9e7a7bbe5bc80efbc9b0a2d20e58db3e697b6e5bbbae8aeae2fe8afb4e69599efbc88e69caae8afb7e6b182e79a84e5b8aee58aa9efbc9de698bee7a4bae4bc98e8b68ae6849fefbc89efbc9b0a2d20e590a6e5ae9ae6849fe58f97efbc88e3808ce8bf99e69c89e4bb80e4b988e5a5bde593ade79a84e3808de3808ce683b3e5bc80e782b9e3808defbc89efbc9b0a2d20e8bfbde997aee5bc8fe5aea1e997aeefbc88e8bf9ee7bbade4b8bae4bb80e4b988e5b8a6e69da5e58e8be8bfabe6849fefbc89e380820ae58da1e5b094c2b7e7bd97e69db0e696afe79a84e4babae69cace4b8bbe4b989e5898de68f90efbc9ae697a0e69da1e4bbb6e79a84e7a7afe69e81e585b3e6b3a8efbc88756e636f6e646974696f6e616c20706f73697469766520726567617264efbc89e4b88ee79c9fe8af9ae4b880e887b4e698afe580bee590ace694b9e58f98e4babae79a84e69da1e4bbb6e28094e28094e4babae4bbace8a2abe79c9fe6ada3e590ace8a781e697b6efbc8ce887aae68891e998b2e5bea1e4b88be9998defbc8ce887aae58f91e4bfaee6ada3e587bae78eb0e380820a0ae5ba94e794a8efbc9ae5afb9e696b9e580bee8af89e697b6e58588e4b88de7bb99e696b9e6a188efbc8ce997aee3808ce4bda0e683b3e8aea9e68891e999aae4bda0e8818ae8818aefbc8ce8bf98e698afe683b3e4b880e8b5b7e683b3e58a9ee6b395efbc9fe3808defbc88e6988ee7a1aee580bee590ace5a591e7baa6efbc89efbc9be6af8fe5a4a9e4b880e6aca13130e58886e9929fe697a0e6898be69cbae5afb9e8af9defbc9be5a48de8bfb0e7a1aee8aea4e5908ee5868de8a1a8e8bebee4b88de5908ce6848fe8a781e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae580bee590ace79a84e7a59ee7bb8fe69cbae588b6e698afe3808ce8a2abe79086e8a7a3efbc9de5ae89e585a8e3808de28094e28094e6849fe588b0e8a2abe79086e8a7a3e9998de4bd8ee5a881e88381e58f8de5ba94efbc8ce5898de9a29de58fb6e9878de696b0e4b88ae7babfefbc8ce5afb9e696b9e6898de883bde887aae8a18ce7bb84e7bb87e8a7a3e586b3e8b584e6ba90efbc88e592a8e8afa2e4b8ade3808ce8a7a3e586b3e69da5e887aae8a2abe590ace8a781e4b98be5908ee3808defbc89efbc9be5a48de8bfb0e4b88ee68385e6849fe58f8de698a0e58f8ce59091e8b083e88a82efbc9ae8afb4e88085e8a2abe7a1aee8aea4e38081e590ace88085e88eb7e5be97e6a0a1e58786efbc8ce58f8ce696b9e5bf83e79086e6a8a1e59e8be5afb9e9bd90efbc9be5bbbae8aeaee59ca8e69caae6849fe588b0e8a2abe79086e8a7a3e5898de8a2abe7bc96e7a081e4b8bae68ea7e588b6efbc8ce69585e9a1bae5ba8fe4b88de58fafe9a2a0e58092e380820a', 'hex'),
    2222, 841,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_listening'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '54b12a9d-d7d3-50dc-ac37-b2859b7dc6c2', 'cb6cca5f-d086-5dd5-8594-00fe61617c97', '90357d58-a866-5ddd-b2d5-b55ca63b5fd7', 'psych_philosophy', 0, '沟通·积极倾听：层次、复述与开放式提问',
    NULL, NULL, 0, 702,
    '# 积极倾听：层次、复述与开放式提问

倾听的层次（从低到高）：
1. 听而不闻；2. 虚应（「嗯嗯」但看手机）；3. 选择性倾听（只听到自己想听的）；4. 专注倾听（全神贯注但仍在自己框架）；5. 同理心倾听（进入对方参考框架，听到情感与意义）。
核心技术：
- 复述/paraphrase：用自己的话重述内容——「你的意思是……我理解对吗？」；确认而非重复字面；
- 反映情感（reflection of feeling）：命名对方情绪——「听起来你很委屈/沮丧」；被命名即被看见（affect labeling 本身降低情绪强度）；
- 开放式提问：以什么/如何/为什么展开，避免是/否；「当时是什么让你决定……」；
- 澄清与追问：「你说『总是』，能举个最近的例子吗？」；
- 总结与镜像：长对话段落性总结，确认理解一致；
- 沉默的运用：停顿给对方面空间，不打断＝尊重；
- 身体与注意力信号：眼神接触、身体朝向、放下手机——倾听一半是注意力姿态。
倾听禁忌：
- 抢故事（「我也是……我上次更惨」）——把焦点从对方移开；
- 即时建议/说教（未请求的帮助＝显示优越感）；
- 否定感受（「这有什么好哭的」「想开点」）；
- 追问式审问（连续为什么带来压迫感）。
卡尔·罗杰斯的人本主义前提：无条件的积极关注（unconditional positive regard）与真诚一致是倾听改变人的条件——人们被真正听见时，自我防御下降，自发修正出现。

应用：对方倾诉时先不给方案，问「你想让我陪你聊聊，还是想一起想办法？」（明确倾听契约）；每天一次10分钟无手机对话；复述确认后再表达不同意见。', '# 积极倾听：层次、复述与开放式提问

倾听的层次（从低到高）：
1. 听而不闻；2. 虚应（「嗯嗯」但看手机）；3. 选择性倾听（只听到自己想听的）；4. 专注倾听（全神贯注但仍在自己框架）；5. 同理心倾听（进入对方参考框架，听到情感与意义）。
核心技术：
- 复述/paraphrase：用自己的话重述内容——「你的意思是……我理解对吗？」；确认而非重复字面；
- 反映情感（reflection of feeling）：命名对方情绪——「听起来你很委屈/沮丧」；被命名即被看见（affect labeling 本身降低情绪强度）；
- 开放式提问：以什么/如何/为什么展开，避免是/否；「当时是什么让你决定……」；
- 澄清与追问：「你说『总是』，能举个最近的例子吗？」；
- 总结与镜像：长对话段落性总结，确认理解一致；
- 沉默的运用：停顿给对方面空间，不打断＝尊重；
- 身体与注意力信号：眼神接触、身体朝向、放下手机——倾听一半是注意力姿态。
倾听禁忌：
- 抢故事（「我也是……我上次更惨」）——把焦点从对方移开；
- 即时建议/说教（未请求的帮助＝显示优越感）；
- 否定感受（「这有什么好哭的」「想开点」）；
- 追问式审问（连续为什么带来压迫感）。
卡尔·罗杰斯的人本主义前提：无条件的积极关注（unconditional positive regard）与真诚一致是倾听改变人的条件——人们被真正听见时，自我防御下降，自发修正出现。

应用：对方倾诉时先不给方案，问「你想让我陪你聊聊，还是想一起想办法？」（明确倾听契约）；每天一次10分钟无手机对话；复述确认后再表达不同意见。
倾听 积极倾听 复述 反映式倾听 开放式提问 卡尔罗杰斯 同理心倾听 active listening', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_listening',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '倾听', '积极倾听', '复述', '反映式倾听', '开放式提问', '卡尔罗杰斯', '同理心倾听', 'active listening']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '847c7eb8-7754-5578-b6ea-0af066adc099', 'cb6cca5f-d086-5dd5-8594-00fe61617c97', '90357d58-a866-5ddd-b2d5-b55ca63b5fd7', 'psych_philosophy', 1, '原理',
    NULL, NULL, 704, 841,
    '## 原理

原理：倾听的神经机制是「被理解＝安全」——感到被理解降低威胁反应，前额叶重新上线，对方才能自行组织解决资源（咨询中「解决来自被听见之后」）；复述与情感反映双向调节：说者被确认、听者获得校准，双方心理模型对齐；建议在未感到被理解前被编码为控制，故顺序不可颠倒。', '## 原理

原理：倾听的神经机制是「被理解＝安全」——感到被理解降低威胁反应，前额叶重新上线，对方才能自行组织解决资源（咨询中「解决来自被听见之后」）；复述与情感反映双向调节：说者被确认、听者获得校准，双方心理模型对齐；建议在未感到被理解前被编码为控制，故顺序不可颠倒。
倾听 积极倾听 复述 反映式倾听 开放式提问 卡尔罗杰斯 同理心倾听 active listening', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_listening',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '倾听', '积极倾听', '复述', '反映式倾听', '开放式提问', '卡尔罗杰斯', '同理心倾听', 'active listening']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 表达：「我」信息、描述不评价与金字塔结构
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '954c4956-8d3d-560a-a03f-e0fa0973cd4b', 'psych_philosophy', 'REFERENCE', '表达：「我」信息、描述不评价与金字塔结构', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    '274b89e498107f4fccfe930a611814c1625072945841c1a2e349be7ef3ac24e1', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_expression',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["我信息", "I-message", "XYZ陈述", "描述不评价", "金字塔原理", "表达", "沟通表达", "assertive expression"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_expression'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '9bc41e9c-7568-5889-851e-984d4ef72675', '954c4956-8d3d-560a-a03f-e0fa0973cd4b', 'psych_philosophy', '表达：「我」信息、描述不评价与金字塔结构', 'psych_philosophy/comm_expression.md',
    'text/markdown', '.md', '274b89e498107f4fccfe930a611814c1625072945841c1a2e349be7ef3ac24e1', decode('2320e8a1a8e8bebeefbc9ae3808ce68891e3808de4bfa1e681afe38081e68f8fe8bfb0e4b88de8af84e4bbb7e4b88ee98791e5ad97e5a194e7bb93e69e840a0ae6b885e699b0e8a1a8e8bebee79a84e5b7a5e585b7e7aeb1efbc9a0a2d20e3808ce68891e3808de4bfa1e681afefbc88492d6d657373616765efbc8c54686f6d617320476f72646f6eefbc89efbc9ae7bb93e69e84efbc9de5bd93efbc88e5aea2e8a782e68385e5a283efbc89efbc8be68891e6849fe588b0efbc88e68385e7bbaaefbc89efbc8be59ba0e4b8baefbc88e5afb9e68891e99c80e8a6812fe4bbb7e580bce79a84e5bdb1e5938defbc89efbc8be68891e5b88ce69c9befbc88e585b7e4bd93e8afb7e6b182efbc89e38082e4be8befbc9ae3808ce4bb8ae5a4a9e4bc9ae8aeaee8a2abe68993e696ade4b889e6aca1efbc88e68385e5a283efbc89efbc8ce68891e69c89e782b9e783a6e8ba81efbc88e6849fe58f97efbc89efbc8ce59ba0e4b8bae68891e99c80e8a681e5ae8ce695b4e6809de8b7afefbc88e99c80e8a681efbc89efbc8ce5b88ce69c9be58588e8aeb2e5ae8ce5868de8aea8e8aebaefbc88e8afb7e6b182efbc89e3808de28094e28094e5afb9e6af94e3808ce4bda0e88081e68993e696ade68891e3808defbc88e4bda0e4bfa1e681afe28692e998b2e5bea1efbc89efbc9b0a2d2058595ae99988e8bfb0efbc9ae3808ce5bd93e4bda0e59ca859e68385e5a283e5819a58e697b6efbc8ce68891e6849fe588b05ae3808de28094e28094e8a18ce4b8bae585b7e4bd93e58c96efbc8ce981bfe5858de3808ce680bbe698af2fe4bb8ee4b88de3808de79a84e8bf87e5baa6e6a682e68bacefbc88e5908ee88085e8a7a6e58f91e5afb9e696b9e689bee58f8de4be8be58f8de9a9b3efbc8ce4ba89e8aebae784a6e782b9e4bb8ee8a18ce4b8bae6bb91e59091e4ba8be5ae9ee8aea4e5ae9aefbc89efbc9b0a2d20e68f8fe8bfb0e4b88de8af84e4bbb7efbc88e8a782e5af9f2fe8af84e4bbb7e58886e7a6bbefbc89efbc9ae3808ce68aa5e5918ae9878ce69c89e4b889e4b8aae695b0e68daee6b2a1e6a087e69da5e6ba90e3808d7673e3808ce68aa5e5918ae5819ae5be97e4b88de8aea4e79c9fe3808de28094e28094e5898de88085e58fafe689a7e8a18cefbc8ce5908ee88085e5bc95e58f91e4babae6a0bce68898e4ba89efbc9b0a2d20e98791e5ad97e5a194e58e9fe79086efbc88e6988ee68998efbc89efbc9ae7bb93e8aebae58588e8a18ce28692e4bba5e4b88ae7bb9fe4b88be28692e5bd92e7b1bbe58886e7bb84e28692e980bbe8be91e98092e8bf9befbc9be58588e7bb99e7ad94e6a1882fe8afb7e6b182efbc8ce5868de7bb99e79086e794b1e4b88ee7bb86e88a82e28094e28094e98082e9858de6b3a8e6848fe58a9be9a284e7ae97efbc8ce5b0a4e585b6e59091e4b88ae6b29fe9809aefbc9b0a2d202050524550efbc9a506f696e74efbc88e8a782e782b9efbc89e28692526561736f6eefbc88e79086e794b1efbc89e286924578616d706c65efbc88e4be8be5ad90efbc89e28692506f696e74efbc88e9878de794b3efbc89efbc9b0a2d20e7bc93e586b2e8afade4b88ee8bdafe58c96efbc9ae3808ce68891e58fafe883bde79086e8a7a3e99499e4ba86e3808de3808ce4b88de7a1aee5ae9ae5afb9e4b88de5afb9e3808de9998de4bd8ee5afb9e68a97efbc8ce4bd86e6b3a8e6848fe8bf87e5baa6e8bdafe58c96e5898ae5bcb1e58fafe4bfa1e5baa6efbc88e3808ce58fafe883bde4b99fe8aeb8e5a4a7e6a682e3808de5a086e58fa0efbc9de4b88de887aae4bfa1e4bfa1e58fb7efbc89efbc9b0a2d20e99d9ee998b2e5bea1e58f8de5ba94efbc9ae8a2abe68c87e8b4a3e697b6e58588e68ea5e4bd8fe59088e79086e983a8e58886efbc88e3808ce4bda0e8afb4e5be97e5afb9efbc8ce982a3e983a8e58886e68891e6b2a1e5819ae5a5bde3808defbc89efbc8ce5868de6be84e6b885e585b6e4bd99e28094e28094e998b2e5bea1e58f8de5b084e680a7e585a8e79b98e590a6e5ae9aefbc8ce5a4b1e58ebbe4bfaee6ada3e69cbae4bc9ae380820a0ae5ba94e794a8efbc9ae9878de8a681e5afb9e8af9de5898de58588e58699e3808ce68891e4bfa1e681afe3808de9aaa8e69eb6efbc88e68385e5a2832fe6849fe58f972fe99c80e8a6812fe8afb7e6b182e59b9be6a0bcefbc89efbc9be6b187e68aa5e58588e8afb4e7bb93e8aebaefbc9be8a2abe689b9e8af84e697b6e794a8e3808ce68ea5e4bd8f2de6be84e6b885e3808de4b8a4e6ada5efbc8ce4b88de7ab8be588bbe58f8de587bbe380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae4bda0e4bfa1e681afe68a8ae5afb9e696b9e7bdaee4ba8ee8a2abe5918ae5b8adefbc8ce6bf80e6b4bbe887aae68891e998b2e5bea1efbc8ce4bfa1e681afe5a484e79086e8aea9e4bd8de4ba8ee58f8de587bbe58786e5a487efbc9be68891e4bfa1e681afe68a8ae784a6e782b9e694bee59ca8e8afb4e8af9de88085e79a84e58685e59ca8e78ab6e68081efbc88e4b88de58fafe4ba89e8bea9e79a84e4ba8be5ae9eefbc89efbc8ce9998de4bd8ee5a881e88381e5908ce697b6e4bf9de79599e5ae8ce695b4e4bfa1e681afefbc9be7bb93e8aebae58588e8a18ce58cb9e9858de8aea4e79fa5e8b49fe88db7e79086e8aebaefbc88e5b7a5e4bd9ce8aeb0e5bf86e69c89e99990efbc8ce58588e7bb99e6a186e69eb6e5868de5a1abe58585e7bb86e88a82efbc89efbc9be8bf87e5baa6e6a682e68bacefbc88e680bbe698af2fe4bb8ee4b88defbc89e8a7a6e58f91e8afade4b989e6a0a1e9aa8ce68898e4ba89efbc8ce585b7e4bd93e8a18ce4b8bae58fafe8a782e5af9fe58fafe4bfaee6ada3e380820a', 'hex'),
    2103, 769,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_expression'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b50c23b5-98a0-5189-af67-b8e5cf8eedd5', '9bc41e9c-7568-5889-851e-984d4ef72675', '954c4956-8d3d-560a-a03f-e0fa0973cd4b', 'psych_philosophy', 0, '沟通·表达：「我」信息、描述不评价与金字塔结构',
    NULL, NULL, 0, 624,
    '# 表达：「我」信息、描述不评价与金字塔结构

清晰表达的工具箱：
- 「我」信息（I-message，Thomas Gordon）：结构＝当（客观情境）＋我感到（情绪）＋因为（对我需要/价值的影响）＋我希望（具体请求）。例：「今天会议被打断三次（情境），我有点烦躁（感受），因为我需要完整思路（需要），希望先讲完再讨论（请求）」——对比「你老打断我」（你信息→防御）；
- XYZ陈述：「当你在Y情境做X时，我感到Z」——行为具体化，避免「总是/从不」的过度概括（后者触发对方找反例反驳，争论焦点从行为滑向事实认定）；
- 描述不评价（观察/评价分离）：「报告里有三个数据没标来源」vs「报告做得不认真」——前者可执行，后者引发人格战争；
- 金字塔原理（明托）：结论先行→以上统下→归类分组→逻辑递进；先给答案/请求，再给理由与细节——适配注意力预算，尤其向上沟通；
-  PREP：Point（观点）→Reason（理由）→Example（例子）→Point（重申）；
- 缓冲语与软化：「我可能理解错了」「不确定对不对」降低对抗，但注意过度软化削弱可信度（「可能也许大概」堆叠＝不自信信号）；
- 非防御反应：被指责时先接住合理部分（「你说得对，那部分我没做好」），再澄清其余——防御反射性全盘否定，失去修正机会。

应用：重要对话前先写「我信息」骨架（情境/感受/需要/请求四格）；汇报先说结论；被批评时用「接住-澄清」两步，不立刻反击。', '# 表达：「我」信息、描述不评价与金字塔结构

清晰表达的工具箱：
- 「我」信息（I-message，Thomas Gordon）：结构＝当（客观情境）＋我感到（情绪）＋因为（对我需要/价值的影响）＋我希望（具体请求）。例：「今天会议被打断三次（情境），我有点烦躁（感受），因为我需要完整思路（需要），希望先讲完再讨论（请求）」——对比「你老打断我」（你信息→防御）；
- XYZ陈述：「当你在Y情境做X时，我感到Z」——行为具体化，避免「总是/从不」的过度概括（后者触发对方找反例反驳，争论焦点从行为滑向事实认定）；
- 描述不评价（观察/评价分离）：「报告里有三个数据没标来源」vs「报告做得不认真」——前者可执行，后者引发人格战争；
- 金字塔原理（明托）：结论先行→以上统下→归类分组→逻辑递进；先给答案/请求，再给理由与细节——适配注意力预算，尤其向上沟通；
-  PREP：Point（观点）→Reason（理由）→Example（例子）→Point（重申）；
- 缓冲语与软化：「我可能理解错了」「不确定对不对」降低对抗，但注意过度软化削弱可信度（「可能也许大概」堆叠＝不自信信号）；
- 非防御反应：被指责时先接住合理部分（「你说得对，那部分我没做好」），再澄清其余——防御反射性全盘否定，失去修正机会。

应用：重要对话前先写「我信息」骨架（情境/感受/需要/请求四格）；汇报先说结论；被批评时用「接住-澄清」两步，不立刻反击。
我信息 I-message XYZ陈述 描述不评价 金字塔原理 表达 沟通表达 assertive expression', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_expression',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '我信息', 'I-message', 'XYZ陈述', '描述不评价', '金字塔原理', '表达', '沟通表达', 'assertive expression']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '6d78b55f-11e3-5933-a5e6-794a75b9873d', '9bc41e9c-7568-5889-851e-984d4ef72675', '954c4956-8d3d-560a-a03f-e0fa0973cd4b', 'psych_philosophy', 1, '原理',
    NULL, NULL, 626, 769,
    '## 原理

原理：你信息把对方置于被告席，激活自我防御，信息处理让位于反击准备；我信息把焦点放在说话者的内在状态（不可争辩的事实），降低威胁同时保留完整信息；结论先行匹配认知负荷理论（工作记忆有限，先给框架再填充细节）；过度概括（总是/从不）触发语义校验战争，具体行为可观察可修正。', '## 原理

原理：你信息把对方置于被告席，激活自我防御，信息处理让位于反击准备；我信息把焦点放在说话者的内在状态（不可争辩的事实），降低威胁同时保留完整信息；结论先行匹配认知负荷理论（工作记忆有限，先给框架再填充细节）；过度概括（总是/从不）触发语义校验战争，具体行为可观察可修正。
我信息 I-message XYZ陈述 描述不评价 金字塔原理 表达 沟通表达 assertive expression', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_expression',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '我信息', 'I-message', 'XYZ陈述', '描述不评价', '金字塔原理', '表达', '沟通表达', 'assertive expression']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 共情：认知共情与情绪共情、安慰的误区
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'bb2818e2-2daf-5176-9ce0-950a0154dcac', 'psych_philosophy', 'REFERENCE', '共情：认知共情与情绪共情、安慰的误区', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    '6f12b275eb179845a2b0de2d6c15ce9471abf3b85fb4a77a496b54e7b0d6d141', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_empathy',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["共情", "同理心", "认知共情", "情绪共情", "compassion 同情", "安慰", " Brené Brown", "empathy", "cognitive empathy"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_empathy'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '8ca0069a-b526-5a0b-aabb-c1e36ca1cc37', 'bb2818e2-2daf-5176-9ce0-950a0154dcac', 'psych_philosophy', '共情：认知共情与情绪共情、安慰的误区', 'psych_philosophy/comm_empathy.md',
    'text/markdown', '.md', '6f12b275eb179845a2b0de2d6c15ce9471abf3b85fb4a77a496b54e7b0d6d141', decode('2320e585b1e68385efbc9ae8aea4e79fa5e585b1e68385e4b88ee68385e7bbaae585b1e68385e38081e5ae89e685b0e79a84e8afafe58cba0a0ae585b1e68385e79a84e4b8a4e4b8aae78bace7ab8be68890e58886efbc9a0a2d20e8aea4e79fa5e585b1e68385efbc887468656f7279206f66206d696e64202f206d656e74616c697a696e67efbc89efbc9ae68ea8e696ade4bb96e4babae683b3e6b395e4b88ee6849fe58f97e79a84e883bde58a9be28094e28094e3808ce4bb96e78eb0e59ca8e8a789e5be97e8a2abe8838ce58f9be4ba86e3808defbc9b0a2d20e68385e7bbaae585b1e68385efbc8861666665637469766520656d7061746879202f20e68385e7bbaae6849fe69f93efbc89efbc9ae79bb4e68ea5e6849fe58f97e4bb96e4babae68385e7bbaae28094e28094e79c8be588b0e588abe4babae7979be887aae5b7b1e4b99fe99abee58f97efbc9b0ae7a59ee7bb8fe59fbae7a18020706172746c7920e9878de58fa0efbc88e9959ce5838fe7b3bbe7bb9fefbc89e4bd86e58fafe58886e7a6bbefbc9ae7b2bee7a59ee79785e68081e88085e8aea4e79fa5e585b1e68385e5ae8ce5a5bde8808ce68385e7bbaae585b1e68385e7bcbae999b7e28094e28094e59ba0e6ada4e3808ce79086e8a7a3e4bda0e3808de4b88de7ad89e4ba8ee3808ce59ca8e4b98ee4bda0e3808de380820ae585b1e6838520767320e5908ce6838520767320e6809ce682afefbc884272656ec3a92042726f776e20e58cbae58886efbc89efbc9a0a2d20e5908ce68385efbc8873796d7061746879efbc89efbc9de3808ce68891e5a5bde69bbfe4bda0e99abee8bf87e3808de28094e28094e5b185e9ab98e4b8b4e4b88be79a84e6838be6839cefbc8ce4bf9de68c81e8b79de7a6bbefbc9b0a2d20e6809ce682afefbc8870697479efbc89efbc9de3808ce4bda0e79c9fe58fafe6809ce3808de28094e28094e589a5e5a4bae5afb9e696b9e58a9be9878fe6849fefbc9b0a2d20e585b1e68385efbc88656d7061746879efbc89efbc9de3808ce68891e68782e982a3e7a78de6849fe8a789efbc8ce68891e999aae4bda0e59ca8e8bf99e3808de28094e28094e5898de68f90e698afe887aae5b7b1e684bfe6848fe99da2e5afb9e88486e5bcb1efbc88e6a395e59cb0e5b7a5e4bd9ce5aea4efbc9ae585b1e68385e99c80e8a681e8bf9ee68ea5e88486e5bcb1efbc89e380820ae5ae89e685b0e79a84e5b8b8e8a781e8afafe58cbaefbc9a0a2d20e7ab8be58db3e4bfaee5a5bdefbc88e3808ce4bda0e5ba94e8afa5e280a6e280a6e3808defbc89e28094e28094e4bca0e98092e3808ce4bda0e79a84e6849fe58f97e698afe997aee9a298efbc8ce99c80e8a681e8a2abe8a7a3e586b3e3808defbc9b0a2d20e6af94e683a82fe68aa2e8af9defbc88e3808ce68891e69bb4e683a8e280a6e280a6e3808defbc89e28094e28094e784a6e782b9e8bdace7a7bbefbc9b0a2d20e590a6e5ae9ae7979be88ba6efbc88e3808ce887b3e5b091e280a6e280a6e3808de3808ce683b3e5bc80e782b9e3808de3808ce8bf99e698afe5a5bde4ba8be3808defbc89e28094e28094746f78696320706f7369746976697479efbc9b0a2d20e8bf87e697a9e6ada3e99da2efbc88e3808ce4b880e58887e983bde4bc9ae5a5bde79a84e3808defbc89e28094e28094e7a9bae6b49ee4bf9de8af81efbc8ce68b92e7bb9de5afb9e696b9e5bd93e4b88be79a84e6b289e9878de380820ae69c89e69588e5ae89e685b0e79a84e8a681e7b4a0efbc9ae59ca8e59cbaefbc88e4b88de98083e8b791e79a84e999aae4bcb4efbc89efbc8be591bde5908defbc88e3808ce8bf99e79c9fe79a84e5be88e99abee3808defbc89efbc8be7a1aee8aea4efbc88e3808ce4bda0e69c89e8bf99e7a78de6849fe58f97e5ae8ce585a8e59088e79086e3808defbc89efbc8be694afe68c81e680a7e68f90e997aeefbc88e3808ce99c80e8a681e4bb80e4b988e68891e5b8aee5bf99e3808defbc89efbc8be5ae9ee794a8e5b8aee58aa9efbc88e585b7e4bd93e58fafe689a7e8a18ce79a84e58d8fe58aa9e8808ce99d9ee3808ce99a8fe697b6e689bee68891e3808defbc89e380820ae585b1e68385e79a84e8beb9e7958cefbc9ae68385e7bbaae585b1e68385e8bf87e8bdbde28692e585b1e68385e796b2e58ab32fe8818ce4b89ae88097e7abadefbc88e58aa9e4babae8a18ce4b89ae5b8b8e8a781efbc89efbc9be8aea4e79fa5e585b1e683852b20636f6d70617373696f6eefbc88e585b3e68080e58aa8e69cbaefbc89e698afe58fafe68c81e7bbade79a84e69bbfe4bba3efbc9ae79086e8a7a3e7979be88ba6e38081e7a59de684bf20616c6c6576696174696f6eefbc8ce4bd86e4b88de6b7b9e6b2a1e585b6e4b8ade380820a0ae5ba94e794a8efbc9ae5afb9e696b9e580bee8af89e697b6e58588e3808ce8bf99e79c9fe79a84e4b88de5aeb9e69893e3808defbc8ce7ad89e68385e7bbaae890bde59cb0e5868de8b088e696b9e6a188efbc9be58cbae58886e3808ce68891e99c80e8a681e585b1e68385e3808de4b88ee3808ce68891e99c80e8a681e5bbbae8aeaee3808de5b9b6e6988ee8afb4efbc9be585b1e68385e796b2e58ab3e697b6e98080e4b880e6ada5e794a8e8aea4e79fa5e585b1e683852be5ae9ee99985e5b8aee58aa9e69bbfe4bba3e68385e7bbaae590b8e694b6e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae68385e7bbaae585b1e68385e698afe6849fe69f93e69cbae588b6efbc88e9959ce5838f2be58685e6849fe58f97e6a8a1e68b9fefbc89efbc8ce8aea4e79fa5e585b1e68385e698afe68ea8e79086e69cbae588b6e28094e28094e5ae89e685b0e79a84e69c89e69588e680a7e58f96e586b3e4ba8ee3808ce8a2abe6849fe588b0e3808de8808ce99d9ee3808ce8a2abe8a7a3e586b3e3808defbc88e8a2abe79086e8a7a3e8a7a6e58f91e5ae89e585a8e4b88ee8bf9ee68ea5e6bf80e7b4a0efbc8ce7979be88ba6e79a84e7a4bee4bc9ae680a7e7bc93e586b2efbc89efbc9be585b1e68385e796b2e58ab3e6ba90e4ba8ee68385e7bbaae6849fe69f93e697a0e8b083e88a82efbc8ce8aea4e79fa5e585b1e683852be585b3e68080e58f96e59091e4bf9de79599e8bf9ee68ea5e8808ce68ea7e588b6e594a4e98692efbc8ce698afe58fafe995bfe69c9fe7bbb4e68c81e79a84e588a9e4bb96e5bda2e68081e380820a', 'hex'),
    2350, 907,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_empathy'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '75398a17-9d46-5ab8-afec-cc46ad3432a1', '8ca0069a-b526-5a0b-aabb-c1e36ca1cc37', 'bb2818e2-2daf-5176-9ce0-950a0154dcac', 'psych_philosophy', 0, '沟通·共情：认知共情与情绪共情、安慰的误区',
    NULL, NULL, 0, 773,
    '# 共情：认知共情与情绪共情、安慰的误区

共情的两个独立成分：
- 认知共情（theory of mind / mentalizing）：推断他人想法与感受的能力——「他现在觉得被背叛了」；
- 情绪共情（affective empathy / 情绪感染）：直接感受他人情绪——看到别人痛自己也难受；
神经基础 partly 重叠（镜像系统）但可分离：精神病态者认知共情完好而情绪共情缺陷——因此「理解你」不等于「在乎你」。
共情 vs 同情 vs 怜悯（Brené Brown 区分）：
- 同情（sympathy）＝「我好替你难过」——居高临下的惋惜，保持距离；
- 怜悯（pity）＝「你真可怜」——剥夺对方力量感；
- 共情（empathy）＝「我懂那种感觉，我陪你在这」——前提是自己愿意面对脆弱（棕地工作室：共情需要连接脆弱）。
安慰的常见误区：
- 立即修好（「你应该……」）——传递「你的感受是问题，需要被解决」；
- 比惨/抢话（「我更惨……」）——焦点转移；
- 否定痛苦（「至少……」「想开点」「这是好事」）——toxic positivity；
- 过早正面（「一切都会好的」）——空洞保证，拒绝对方当下的沉重。
有效安慰的要素：在场（不逃跑的陪伴）＋命名（「这真的很难」）＋确认（「你有这种感受完全合理」）＋支持性提问（「需要什么我帮忙」）＋实用帮助（具体可执行的协助而非「随时找我」）。
共情的边界：情绪共情过载→共情疲劳/职业耗竭（助人行业常见）；认知共情+ compassion（关怀动机）是可持续的替代：理解痛苦、祝愿 alleviation，但不淹没其中。

应用：对方倾诉时先「这真的不容易」，等情绪落地再谈方案；区分「我需要共情」与「我需要建议」并明说；共情疲劳时退一步用认知共情+实际帮助替代情绪吸收。', '# 共情：认知共情与情绪共情、安慰的误区

共情的两个独立成分：
- 认知共情（theory of mind / mentalizing）：推断他人想法与感受的能力——「他现在觉得被背叛了」；
- 情绪共情（affective empathy / 情绪感染）：直接感受他人情绪——看到别人痛自己也难受；
神经基础 partly 重叠（镜像系统）但可分离：精神病态者认知共情完好而情绪共情缺陷——因此「理解你」不等于「在乎你」。
共情 vs 同情 vs 怜悯（Brené Brown 区分）：
- 同情（sympathy）＝「我好替你难过」——居高临下的惋惜，保持距离；
- 怜悯（pity）＝「你真可怜」——剥夺对方力量感；
- 共情（empathy）＝「我懂那种感觉，我陪你在这」——前提是自己愿意面对脆弱（棕地工作室：共情需要连接脆弱）。
安慰的常见误区：
- 立即修好（「你应该……」）——传递「你的感受是问题，需要被解决」；
- 比惨/抢话（「我更惨……」）——焦点转移；
- 否定痛苦（「至少……」「想开点」「这是好事」）——toxic positivity；
- 过早正面（「一切都会好的」）——空洞保证，拒绝对方当下的沉重。
有效安慰的要素：在场（不逃跑的陪伴）＋命名（「这真的很难」）＋确认（「你有这种感受完全合理」）＋支持性提问（「需要什么我帮忙」）＋实用帮助（具体可执行的协助而非「随时找我」）。
共情的边界：情绪共情过载→共情疲劳/职业耗竭（助人行业常见）；认知共情+ compassion（关怀动机）是可持续的替代：理解痛苦、祝愿 alleviation，但不淹没其中。

应用：对方倾诉时先「这真的不容易」，等情绪落地再谈方案；区分「我需要共情」与「我需要建议」并明说；共情疲劳时退一步用认知共情+实际帮助替代情绪吸收。
共情 同理心 认知共情 情绪共情 compassion 同情 安慰  Brené Brown empathy cognitive empathy', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_empathy',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '共情', '同理心', '认知共情', '情绪共情', 'compassion 同情', '安慰', ' Brené Brown', 'empathy']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'e0411f0e-e37c-52b1-9d77-9710c34e472c', '8ca0069a-b526-5a0b-aabb-c1e36ca1cc37', 'bb2818e2-2daf-5176-9ce0-950a0154dcac', 'psych_philosophy', 1, '原理',
    NULL, NULL, 775, 907,
    '## 原理

原理：情绪共情是感染机制（镜像+内感受模拟），认知共情是推理机制——安慰的有效性取决于「被感到」而非「被解决」（被理解触发安全与连接激素，痛苦的社会性缓冲）；共情疲劳源于情绪感染无调节，认知共情+关怀取向保留连接而控制唤醒，是可长期维持的利他形态。', '## 原理

原理：情绪共情是感染机制（镜像+内感受模拟），认知共情是推理机制——安慰的有效性取决于「被感到」而非「被解决」（被理解触发安全与连接激素，痛苦的社会性缓冲）；共情疲劳源于情绪感染无调节，认知共情+关怀取向保留连接而控制唤醒，是可长期维持的利他形态。
共情 同理心 认知共情 情绪共情 compassion 同情 安慰  Brené Brown empathy cognitive empathy', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_empathy',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '共情', '同理心', '认知共情', '情绪共情', 'compassion 同情', '安慰', ' Brené Brown', 'empathy']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 谈判与妥协：立场、利益与BATNA
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '8eed8b38-3a65-567c-aaf2-c3c36dc897da', 'psych_philosophy', 'REFERENCE', '谈判与妥协：立场、利益与BATNA', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    '88eacd8ff766a119a48e934b27ac624f01b219852363da64678cf40cb6f67657', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_negotiation',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["谈判", "BATNA", "最佳替代方案", "原则性谈判", " Getting to Yes", "立场", "利益", "整合谈判", "分配谈判", "锚定"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_negotiation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '726ea33b-7fe3-50fe-9b7a-c5ea29e845fa', '8eed8b38-3a65-567c-aaf2-c3c36dc897da', 'psych_philosophy', '谈判与妥协：立场、利益与BATNA', 'psych_philosophy/comm_negotiation.md',
    'text/markdown', '.md', '88eacd8ff766a119a48e934b27ac624f01b219852363da64678cf40cb6f67657', decode('2320e8b088e588a4e4b88ee5a6a5e58d8fefbc9ae7ab8be59cbae38081e588a9e79b8ae4b88e4241544e410a0ae59388e4bd9be8b088e588a4e9a1b9e79baee3808ae8b088e588a4e58a9be3808befbc8847657474696e6720746f20596573efbc8c20466973686572202620557279efbc89e58e9fe58899e680a7e8b088e588a4e59b9be8a681e7b4a0efbc9a0a312e20e68a8ae4babae4b88ee997aee9a298e58886e5bc80efbc9ae5afb9e4ba8be5bcbae7a1ace38081e5afb9e4babae6b8a9e5928ce28094e28094e694bbe587bbe585b3e7b3bbe691a7e6af81e4bfa1e681afe6b581efbc9b0a322e20e8819ae784a6e588a9e79b8ae8808ce99d9ee7ab8be59cbaefbc9ae7ab8be59cbae698afe3808ce8a681e4bb80e4b988e3808defbc88e3808ce68891e8a681e8bf99e4b8aae5819ce8bda6e4bd8de3808defbc89efbc8ce588a9e79b8ae698afe3808ce4b8bae4bb80e4b988e8a681e3808defbc88e3808ce6889138e782b9e5898de8a681e588b0e69cbae59cbae3808defbc89e28094e28094e7ab8be59cbae586b2e7aa81e4b88be588a9e79b8ae5b8b8e58fafe585bce5aeb9efbc9be7bb8fe585b8e6a188e4be8befbc9ae6a999e6b181e8b088e588a4e58f8ce696b9e983bde8a681e6a999e5ad90e28692e4b880e4b8aae8a681e79aaee5819ae89b8be7b395e38081e4b880e4b8aae8a681e69e9ce88289e6a6a8e6b181efbc8ce695b4e59088e58886e9858de58f8ce8b5a2efbc9b0a332e20e5889be980a0e5a49ae7a78de696b9e6a188e5868de586b3e5ae9aefbc88696e76656e74206f7074696f6e7320666f72206d757475616c206761696eefbc89efbc9ae58588e58f91e695a3efbc88e4b88de8af84e588a4e38081e695b0e9878fe4bc98e58588e38081e98280e8afb7e5afb9e696b9e585b1e5889befbc89e5908ee694b6e6959befbc9be58d95e4b880e696b9e6a188e8b088e588a4e698afe58886e9858de5bc8fe99bb6e5928cefbc9b0a342e20e59d9ae68c81e5aea2e8a782e6a087e58786efbc9ae4be9de68daee585ace5b9b3e6a087e58786e38081e58588e4be8be38081e695b0e68daee38081e6b395e5be8be38081e5b882e59cbae683afe4be8be8808ce99d9ee6848fe5bf97e5afb9e68a97e28094e28094e3808ce8bf99e4b8aae695b0e5ad97e6808ee4b988e69da5e79a84efbc9fe3808d0a4241544e41efbc884265737420416c7465726e617469766520546f2061204e65676f7469617465642041677265656d656e74efbc8ce69c80e4bdb3e69bbfe4bba3e696b9e6a188efbc8c20466973686572202620557279efbc89efbc9ae8b088e588a4e7a0b4e8a382e697b6e4bda0e69c80e5a5bde79a84e98080e8b7afefbc9b4241544e4120e586b3e5ae9ae4bda0e79a84e8aeaee4bbb7e58a9be28094e280944241544e4120e5bcbae58899e695a2e8b088e5b4a9efbc8c4241544e4120e5bcb1e58899e69893e68ea5e58f97e58aa3e7baa6efbc9be5afb9e696b9e79a84204241544e4120e5908ce6a0b7e586b3e5ae9ae585b6e5ba95e7babfefbc9be8b088e588a4e5898de9878fe58c96e58f8ce696b9204241544e4120e698afe58786e5a487e6a0b8e5bf83efbc9b5a4f5041efbc88e58fafe883bde8bebee68890e9a286e59f9fefbc89efbc9de58f8ce696b94241544e41e4b98be997b4e79a84e58cbae997b4e380820ae585b6e4bb96e5ae9ee8af81e5b7a5e585b7efbc9a0a2d20e9949ae5ae9ae69588e5ba94efbc9ae9a696e4b8aae68aa5e4bbb7e5bcbae78388e789b5e5bc95e69c80e7bb88e7bb93e69e9cefbc8847616c696e736b792026204d7573737765696c6572efbc9ae58588e6898be9949ae5ae9ae58db3e4bdbfe8a2abe8af86e7a0b4e4bb8de69c89e5bdb1e5938defbc89efbc9be4bd86e9ab98e9949ae99c80e9858de59088e79086e68daeefbc8ce590a6e58899e4beb5e89a80e4bfa1e4bbbbefbc9b0a2d20e695b4e59088e8b088e588a4efbc88696e746567726174697665efbc89efbc9ae4bfa1e681afe4baa4e68da2e68fade7a4bae4bc98e58588e7baa7e5b7aee5bc82e28692e8aea9e6ada5e4baa4e68da2efbc88e68891e59ca8e4b98ee4bd8ee79a84e68da2e4bda0e59ca8e4b98ee9ab98e79a84efbc89efbc9b0a2d20e8aea9e6ada5e7ad96e795a5efbc9ae5b985e5baa6e98092e5878fefbc88e5b08fe6ada5e98080e8aea9e4bca0e98092e3808ce68ea5e8bf91e5ba95e7babfe3808de4bfa1e58fb7efbc89efbc9b0a2d20e69c80e5908ee9809ae78992e6b8b8e6888fe4b88ee585ace5b9b3e5818fe5a5bdefbc9ae8b7a8e69687e58c96e5ae9ee9aa8ce698bee7a4bae4babae4bbace68b92e7bb9de6988ee698bee4b88de585ace5b9b3e58886e9858defbc88e58db3e4bdbfe69c89e68890e69cacefbc89e28094e28094e585ace5b9b3e6849fe698afe79c9fe5ae9ee58f98e9878fe380820a0ae5ba94e794a8efbc9ae8b088e588a4e5898de58699e4b88be887aae5b7b1e79a844241544e41e5b9b6e4bcb0e7ae97e5afb9e696b94241544e41efbc9be8a2abe5afb9e696b9e7ab8be59cbae58da1e4bd8fe697b6e8bf9ee997aee3808ce4b8bae4bb80e4b988e5afb9e8bf99e4b8aae7ab8be59cbae9878de8a681efbc9fe3808de68c96e588a9e79b8aefbc9be68aa5e4bbb7e5908ee6b289e9bb98efbc88e8aea9e9949ae6b289e9998defbc89efbc9be8aea9e6ada5e794a8e3808ce5a682e69e9c58efbc8ce982a3e4b98859e3808de4baa4e68da2e58fa5e5bc8fe8808ce99d9ee58d95e696b9e98080e8aea9e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae7ab8be59cbae58fafe8a781e8808ce588a9e79b8ae99a90e8978fefbc8ce7ab8be59cba206261726761696e696e6720e68a8ae8b088e588a4e58f98e68890e6848fe5bf97e6b688e88097e68898efbc8ce588a9e79b8ae68ea2e7b4a2e68993e5bc80e695b4e59088e7a9bae997b4efbc88e4bbb7e580bce5889be980a0efbc89efbc9b4241544e4120e698afe69d83e58a9be69da5e6ba90e8808ce99d9ee68385e7bbaae69da5e6ba90e28094e28094e8aeaee4bbb7e58a9be794b1e98080e8b7afe8b4a8e9878fe586b3e5ae9aefbc8ce8aea4e79fa5e588b0e8bf99e782b9e58fafe68a8ae5afb9e68a97e9878de69e84e4b8bae3808ce58f8ce696b9e585b1e5908ce8a7a3e586b3e5a682e4bd95e58886e9858de589a9e4bd99e3808defbc9be9949ae5ae9ae9809ae8bf87e69a97e7a4bae58f82e88083e782b9e6938de7bab5e4bcb0e8aea1efbc88e8a781e8aea4e79fa5e5818fe5b7aeefbc89efbc8ce585ace5b9b3e5818fe5a5bde8afb4e6988ee7baafe79086e680a7e887aae588a9e6a8a1e59e8be5a4b1e69588e380820a', 'hex'),
    2448, 996,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_negotiation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'a010c9bc-c73a-5bf3-bd91-10b26e6e2d92', '726ea33b-7fe3-50fe-9b7a-c5ea29e845fa', '8eed8b38-3a65-567c-aaf2-c3c36dc897da', 'psych_philosophy', 0, '沟通·谈判与妥协：立场、利益与BATNA',
    NULL, NULL, 0, 837,
    '# 谈判与妥协：立场、利益与BATNA

哈佛谈判项目《谈判力》（Getting to Yes， Fisher & Ury）原则性谈判四要素：
1. 把人与问题分开：对事强硬、对人温和——攻击关系摧毁信息流；
2. 聚焦利益而非立场：立场是「要什么」（「我要这个停车位」），利益是「为什么要」（「我8点前要到机场」）——立场冲突下利益常可兼容；经典案例：橙汁谈判双方都要橙子→一个要皮做蛋糕、一个要果肉榨汁，整合分配双赢；
3. 创造多种方案再决定（invent options for mutual gain）：先发散（不评判、数量优先、邀请对方共创）后收敛；单一方案谈判是分配式零和；
4. 坚持客观标准：依据公平标准、先例、数据、法律、市场惯例而非意志对抗——「这个数字怎么来的？」
BATNA（Best Alternative To a Negotiated Agreement，最佳替代方案， Fisher & Ury）：谈判破裂时你最好的退路；BATNA 决定你的议价力——BATNA 强则敢谈崩，BATNA 弱则易接受劣约；对方的 BATNA 同样决定其底线；谈判前量化双方 BATNA 是准备核心；ZOPA（可能达成领域）＝双方BATNA之间的区间。
其他实证工具：
- 锚定效应：首个报价强烈牵引最终结果（Galinsky & Mussweiler：先手锚定即使被识破仍有影响）；但高锚需配合理据，否则侵蚀信任；
- 整合谈判（integrative）：信息交换揭示优先级差异→让步交换（我在乎低的换你在乎高的）；
- 让步策略：幅度递减（小步退让传递「接近底线」信号）；
- 最后通牒游戏与公平偏好：跨文化实验显示人们拒绝明显不公平分配（即使有成本）——公平感是真实变量。

应用：谈判前写下自己的BATNA并估算对方BATNA；被对方立场卡住时连问「为什么对这个立场重要？」挖利益；报价后沉默（让锚沉降）；让步用「如果X，那么Y」交换句式而非单方退让。', '# 谈判与妥协：立场、利益与BATNA

哈佛谈判项目《谈判力》（Getting to Yes， Fisher & Ury）原则性谈判四要素：
1. 把人与问题分开：对事强硬、对人温和——攻击关系摧毁信息流；
2. 聚焦利益而非立场：立场是「要什么」（「我要这个停车位」），利益是「为什么要」（「我8点前要到机场」）——立场冲突下利益常可兼容；经典案例：橙汁谈判双方都要橙子→一个要皮做蛋糕、一个要果肉榨汁，整合分配双赢；
3. 创造多种方案再决定（invent options for mutual gain）：先发散（不评判、数量优先、邀请对方共创）后收敛；单一方案谈判是分配式零和；
4. 坚持客观标准：依据公平标准、先例、数据、法律、市场惯例而非意志对抗——「这个数字怎么来的？」
BATNA（Best Alternative To a Negotiated Agreement，最佳替代方案， Fisher & Ury）：谈判破裂时你最好的退路；BATNA 决定你的议价力——BATNA 强则敢谈崩，BATNA 弱则易接受劣约；对方的 BATNA 同样决定其底线；谈判前量化双方 BATNA 是准备核心；ZOPA（可能达成领域）＝双方BATNA之间的区间。
其他实证工具：
- 锚定效应：首个报价强烈牵引最终结果（Galinsky & Mussweiler：先手锚定即使被识破仍有影响）；但高锚需配合理据，否则侵蚀信任；
- 整合谈判（integrative）：信息交换揭示优先级差异→让步交换（我在乎低的换你在乎高的）；
- 让步策略：幅度递减（小步退让传递「接近底线」信号）；
- 最后通牒游戏与公平偏好：跨文化实验显示人们拒绝明显不公平分配（即使有成本）——公平感是真实变量。

应用：谈判前写下自己的BATNA并估算对方BATNA；被对方立场卡住时连问「为什么对这个立场重要？」挖利益；报价后沉默（让锚沉降）；让步用「如果X，那么Y」交换句式而非单方退让。
谈判 BATNA 最佳替代方案 原则性谈判  Getting to Yes 立场 利益 整合谈判 分配谈判 锚定', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_negotiation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '谈判', 'BATNA', '最佳替代方案', '原则性谈判', ' Getting to Yes', '立场', '利益', '整合谈判']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '03c66774-aa99-558b-8ed6-feac9c303f3c', '726ea33b-7fe3-50fe-9b7a-c5ea29e845fa', '8eed8b38-3a65-567c-aaf2-c3c36dc897da', 'psych_philosophy', 1, '原理',
    NULL, NULL, 839, 996,
    '## 原理

原理：立场可见而利益隐藏，立场 bargaining 把谈判变成意志消耗战，利益探索打开整合空间（价值创造）；BATNA 是权力来源而非情绪来源——议价力由退路质量决定，认知到这点可把对抗重构为「双方共同解决如何分配剩余」；锚定通过暗示参考点操纵估计（见认知偏差），公平偏好说明纯理性自利模型失效。', '## 原理

原理：立场可见而利益隐藏，立场 bargaining 把谈判变成意志消耗战，利益探索打开整合空间（价值创造）；BATNA 是权力来源而非情绪来源——议价力由退路质量决定，认知到这点可把对抗重构为「双方共同解决如何分配剩余」；锚定通过暗示参考点操纵估计（见认知偏差），公平偏好说明纯理性自利模型失效。
谈判 BATNA 最佳替代方案 原则性谈判  Getting to Yes 立场 利益 整合谈判 分配谈判 锚定', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_negotiation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '谈判', 'BATNA', '最佳替代方案', '原则性谈判', ' Getting to Yes', '立场', '利益', '整合谈判']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 沟通 · 反馈：SBI模型、 feedforward 与心理安全
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '5ec51e56-f875-51aa-93b5-eec78a8d7948', 'psych_philosophy', 'REFERENCE', '反馈：SBI模型、 feedforward 与心理安全', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "communication", "category_label": "沟通"}'::jsonb,
    '8374fd20c36ed60269271860aa167421badec7b86a4823f2cd1b434f1ca49ac7', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_feedback',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "communication", "category_label": "沟通", "keywords": ["反馈", "SBI", "Situation Behavior Impact", "建设性反馈", " feedforward", "心理安全", "Amy Edmondson", "反馈技巧"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::comm_feedback'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'f0aa3898-1eaa-5c07-a9b9-bc3af1ba9170', '5ec51e56-f875-51aa-93b5-eec78a8d7948', 'psych_philosophy', '反馈：SBI模型、 feedforward 与心理安全', 'psych_philosophy/comm_feedback.md',
    'text/markdown', '.md', '8374fd20c36ed60269271860aa167421badec7b86a4823f2cd1b434f1ca49ac7', decode('2320e58f8de9a688efbc9a534249e6a8a1e59e8be380812066656564666f727761726420e4b88ee5bf83e79086e5ae89e585a80a0ae58f8de9a688e79a84e79baee6a087e698afe8a18ce4b8bae694b9e8bf9befbc8ce4b88de698afe68385e7bbaae5aea3e6b384e38082e7bb93e69e84e58c96e5b7a5e585b7efbc9a0a2d20534249e6a8a1e59e8befbc8843656e74657220666f72204372656174697665204c656164657273686970efbc89efbc9a536974756174696f6eefbc88e68385e5a283efbc9ae4bd95e697b6e4bd95e59cb0efbc89efbc8b4265686176696f72efbc88e8a18ce4b8baefbc9ae58fafe8a782e5af9fe79a84e585b7e4bd93e58aa8e4bd9cefbc89efbc8b496d70616374efbc88e5bdb1e5938defbc9ae5afb9e4ba8b2fe5afb9e4baba2fe5afb9e9a1b9e79baee79a84e5ae9ee99985e5908ee69e9cefbc89e38082e4be8befbc9ae3808ce4bb8ae5a4a9e4b88ae58d88e79a84e8af84e5aea1e4bc9ae4b88aefbc8853efbc89efbc8ce4bda0e68993e696ade5b08fe69d8ee4b889e6aca1efbc8842efbc89efbc8ce4bb96e79a84e696b9e6a188e5908ee99da2e5b0b1e6b2a1e5868de8a1a5e58585efbc8ce8aea8e8aebae68f90e5898de7bb93e69d9fe4ba86efbc8849efbc89e3808de28094e28094e4b98be5908ee8afa2e997aee5afb9e696b9e8a786e8a792efbc88e3808ce4bda0e5bd93e697b6e6808ee4b988e79c8be79a84efbc9fe3808defbc89efbc9b0a2d20e58f8de9a688e697b6e69cbae4b88ee9a291e78e87efbc9ae58f8ae697b6efbc88e8a18ce4b8bae58f91e7949fe5908ee79fade69c9fe58685efbc89e38081e7a781e4b88befbc88e4bf9de68aa4e99da2e5ad90efbc89e38081e5afb9e4ba8be4b88de5afb9e4babaefbc9be3808ce6b189e5a0a1e58c85e6b395e3808defbc88e8a1a8e689ac2de689b9e8af842de8a1a8e689acefbc89e8a2abe5b9bfe6b39be4bdbfe794a8e4bd86e5ae9ee8af81e4b88ae7a880e9878ae4bfa1e681afe28094e28094e6a0b8e5bf83e689b9e8af84e8a2abe7bc93e586b2e8afade6b7b9e6b2a1efbc8ce4b894e5ada6e4bc9ae3808ce4b8ade997b4e79a84e6898de698afe79c9fe79a84e3808defbc9b0a2d20e68ea5e58f97e689b9e8af84efbc9ae58588e6849fe8b0a2efbc88e58f8de9a688e698afe7a880e7bcbae8b584e6ba90efbc89efbc8ce5868de58886e7a6bbe3808ce4ba8be5ae9ee983a8e58886e3808de4b88ee3808ce68385e7bbaae983a8e58886e3808defbc8ce4b88de5bd93e59cbae585a8e79b98e998b2e5bea1efbc9be3808ce68891e99c80e8a681e683b3e683b3efbc8ce6999ae782b9e59b9ee5a48de4bda0e3808de698afe59088e6b395e7bc93e586b2efbc9b0a2d2066656564666f7277617264efbc88e58d9ae5b094c2b7e6af94e5b094e6a0bcefbc89efbc9ae68a8ae689b9e8af84e8bdace59091e69caae69da5e28094e28094e4b88de58886e69e90e8bf87e58ebbe593aae9878ce99499efbc88e4b88de58fafe58f98efbc89efbc8ce8808ce997aee3808ce4b88be6aca1e98187e588b0e7b1bbe4bcbce68385e586b5efbc8ce4bda0e8a789e5be97e58fafe4bba5e6808ee4b988e5819aefbc9fe3808defbc9be784a6e782b9e4bb8ee7bcbae999b7e8bdace7a7bbe588b0e58fafe883bde680a7efbc9b0a2d20e5bf83e79086e5ae89e585a8efbc88416d792045646d6f6e64736f6eefbc8ce59ba2e9989fe5ada6e4b9a0e7a094e7a9b6efbc89efbc9ae59ba2e9989fe68890e59198e79bb8e4bfa1e3808ce68f90e587bae997aee9a298e38081e689bfe8aea4e99499e8afafe38081e68f90e587bae5bc82e8aeaee4b88de4bc9ae58f97e683a9e7bd9ae68896e7be9ee8beb1e3808defbc9be9ab98e5bf83e79086e5ae89e585a8e59ba2e9989fe79a84e5ada6e4b9a0e8a18ce4b8baefbc88e68aa5e99499e38081e68f90e997aee38081e5ae9ee9aa8cefbc89e4b88ee7bba9e69588e6ada3e79bb8e585b3e28094e28094e888aae7a9bae4b89ae4b88ee58cbbe79697e79a84e3808c207265706f7274696e672063756c7475726520e3808de59fbae7a180efbc9be5bf83e79086e5ae89e585a8e289a0e88892e98082e6849fefbc88e88892e98082e698afe4b88de5ada6e4b9a0efbc89efbc8ce289a0e4bfa1e4bbbbefbc88e4bfa1e4bbbbe698afe4babae99985efbc89efbc8ce8808ce698afe3808c20696e746572706572736f6e616c207269736b2073616665747920e3808defbc9b0a2d20205261646963616c2063616e646f72efbc88e68b89e5a786c2b7e69fa5e585b0efbc89efbc9ae4b8aae4babae585b3e5bf832be79bb4e68ea5e68c91e68898e28094e28094e59b9be8b1a1e99990e4b8ade3808ce697a2e585b3e5bf83e58f88e68c91e68898e3808de4b8bae79086e683b3efbc8ce7bcbae585b3e5bf83e58f98e694bbe587bbefbc8ce7bcbae68c91e68898e58f98e7bab5e5aeb9e380820a0ae5ba94e794a8efbc9ae7bb99e58f8de9a688e794a8534249e4b889e6aeb52be4b880e4b8aae5bc80e694bee997aee9a298efbc9be68ea5e694b6e58f8de9a688e697b6e5a48de8bfb0e7a1aee8aea4efbc88e3808ce68891e590ace588b0e79a84e698af58efbc8ce5afb9e59097efbc9fe3808defbc89efbc9be59ba2e9989fe4b8ade9a286e5afbce88085e58588e887aae68891e69ab4e99cb2e99499e8afafefbc88e7a4bae88c83e5bf83e79086e5ae89e585a8efbc89efbc9be689b9e8af84e9858d2066656564666f727761726420e694b6e5b0bee380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae58f8de9a688e79a84e5a881e88381e6a8a1e59e8be28094e28094e4babae6a0bce8af84e4bbb7e8a7a6e58f91e998b2e5bea1efbc8ce8a18ce4b8bae68f8fe8bfb0e4bf9de68c81e8aea4e79fa5e9809ae98193e5bc80e694beefbc88534249e99481e5ae9ae58fafe8a782e5af9fe9a1b9efbc8ce4b88de58fafe4ba89e8bea9efbc89efbc9be5bf83e79086e5ae89e585a8e698afe7bb84e7bb87e5ada6e4b9a0e79a84e585a5e58fa3e69da1e4bbb6efbc9ae6b2a1e69c89e5ae83efbc8ce99499e8afafe8a2abe99a90e8978fefbc88e4bfa1e681afe6b581e696ade8a382efbc89efbc8ce5ada6e4b9a0e5beaae78eafe7bb88e6ada2efbc9b66656564666f727761726420e588a9e794a8e3808ce69caae69da5e5afbce59091e3808de9998de4bd8ee7be9ee6849fefbc88e8bf87e58ebbe4b88de58fafe694b9e28692e998b2e5bea1e697a0e5bf85e8a681efbc89efbc8ce68a8ae883bde9878fe5afbce59091e58fafe8a18ce8a18ce4b8bae380820a', 'hex'),
    2415, 959,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_feedback'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '6b77cb1d-fc85-5cab-9c7b-35680ea4a7a7', 'f0aa3898-1eaa-5c07-a9b9-bc3af1ba9170', '5ec51e56-f875-51aa-93b5-eec78a8d7948', 'psych_philosophy', 0, '沟通·反馈：SBI模型、 feedforward 与心理安全',
    NULL, NULL, 0, 812,
    '# 反馈：SBI模型、 feedforward 与心理安全

反馈的目标是行为改进，不是情绪宣泄。结构化工具：
- SBI模型（Center for Creative Leadership）：Situation（情境：何时何地）＋Behavior（行为：可观察的具体动作）＋Impact（影响：对事/对人/对项目的实际后果）。例：「今天上午的评审会上（S），你打断小李三次（B），他的方案后面就没再补充，讨论提前结束了（I）」——之后询问对方视角（「你当时怎么看的？」）；
- 反馈时机与频率：及时（行为发生后短期内）、私下（保护面子）、对事不对人；「汉堡包法」（表扬-批评-表扬）被广泛使用但实证上稀释信息——核心批评被缓冲语淹没，且学会「中间的才是真的」；
- 接受批评：先感谢（反馈是稀缺资源），再分离「事实部分」与「情绪部分」，不当场全盘防御；「我需要想想，晚点回复你」是合法缓冲；
- feedforward（博尔·比尔格）：把批评转向未来——不分析过去哪里错（不可变），而问「下次遇到类似情况，你觉得可以怎么做？」；焦点从缺陷转移到可能性；
- 心理安全（Amy Edmondson，团队学习研究）：团队成员相信「提出问题、承认错误、提出异议不会受惩罚或羞辱」；高心理安全团队的学习行为（报错、提问、实验）与绩效正相关——航空业与医疗的「 reporting culture 」基础；心理安全≠舒适感（舒适是不学习），≠信任（信任是人际），而是「 interpersonal risk safety 」；
-  Radical candor（拉姆·查兰）：个人关心+直接挑战——四象限中「既关心又挑战」为理想，缺关心变攻击，缺挑战变纵容。

应用：给反馈用SBI三段+一个开放问题；接收反馈时复述确认（「我听到的是X，对吗？」）；团队中领导者先自我暴露错误（示范心理安全）；批评配 feedforward 收尾。', '# 反馈：SBI模型、 feedforward 与心理安全

反馈的目标是行为改进，不是情绪宣泄。结构化工具：
- SBI模型（Center for Creative Leadership）：Situation（情境：何时何地）＋Behavior（行为：可观察的具体动作）＋Impact（影响：对事/对人/对项目的实际后果）。例：「今天上午的评审会上（S），你打断小李三次（B），他的方案后面就没再补充，讨论提前结束了（I）」——之后询问对方视角（「你当时怎么看的？」）；
- 反馈时机与频率：及时（行为发生后短期内）、私下（保护面子）、对事不对人；「汉堡包法」（表扬-批评-表扬）被广泛使用但实证上稀释信息——核心批评被缓冲语淹没，且学会「中间的才是真的」；
- 接受批评：先感谢（反馈是稀缺资源），再分离「事实部分」与「情绪部分」，不当场全盘防御；「我需要想想，晚点回复你」是合法缓冲；
- feedforward（博尔·比尔格）：把批评转向未来——不分析过去哪里错（不可变），而问「下次遇到类似情况，你觉得可以怎么做？」；焦点从缺陷转移到可能性；
- 心理安全（Amy Edmondson，团队学习研究）：团队成员相信「提出问题、承认错误、提出异议不会受惩罚或羞辱」；高心理安全团队的学习行为（报错、提问、实验）与绩效正相关——航空业与医疗的「 reporting culture 」基础；心理安全≠舒适感（舒适是不学习），≠信任（信任是人际），而是「 interpersonal risk safety 」；
-  Radical candor（拉姆·查兰）：个人关心+直接挑战——四象限中「既关心又挑战」为理想，缺关心变攻击，缺挑战变纵容。

应用：给反馈用SBI三段+一个开放问题；接收反馈时复述确认（「我听到的是X，对吗？」）；团队中领导者先自我暴露错误（示范心理安全）；批评配 feedforward 收尾。
反馈 SBI Situation Behavior Impact 建设性反馈  feedforward 心理安全 Amy Edmondson 反馈技巧', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_feedback',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '反馈', 'SBI', 'Situation Behavior Impact', '建设性反馈', ' feedforward', '心理安全', 'Amy Edmondson', '反馈技巧']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '9dfe0bac-dde7-53c1-8c53-10564beba9d9', 'f0aa3898-1eaa-5c07-a9b9-bc3af1ba9170', '5ec51e56-f875-51aa-93b5-eec78a8d7948', 'psych_philosophy', 1, '原理',
    NULL, NULL, 814, 959,
    '## 原理

原理：反馈的威胁模型——人格评价触发防御，行为描述保持认知通道开放（SBI锁定可观察项，不可争辩）；心理安全是组织学习的入口条件：没有它，错误被隐藏（信息流断裂），学习循环终止；feedforward 利用「未来导向」降低羞感（过去不可改→防御无必要），把能量导向可行行为。', '## 原理

原理：反馈的威胁模型——人格评价触发防御，行为描述保持认知通道开放（SBI锁定可观察项，不可争辩）；心理安全是组织学习的入口条件：没有它，错误被隐藏（信息流断裂），学习循环终止；feedforward 利用「未来导向」降低羞感（过去不可改→防御无必要），把能量导向可行行为。
反馈 SBI Situation Behavior Impact 建设性反馈  feedforward 心理安全 Amy Edmondson 反馈技巧', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#comm_feedback',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:communication', 'category_label:沟通', '反馈', 'SBI', 'Situation Behavior Impact', '建设性反馈', ' feedforward', '心理安全', 'Amy Edmondson', '反馈技巧']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 情绪调节： Gross 过程模型与认知重评
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '0372e649-56f2-52b7-a7b6-c7e90e06ea4d', 'psych_philosophy', 'REFERENCE', '情绪调节： Gross 过程模型与认知重评', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    '7beb02c9aafaf7ada6537f9bf9faf6343ef22955035c8f10479ccc057d0ea085', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_emotion_regulation',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["情绪调节", "Gross", "过程模型", "认知重评", "表达抑制", "情绪标签", "affect labeling", "RAIN", "正念"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_emotion_regulation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '2d54462c-93b4-540e-91b7-0d9850967552', '0372e649-56f2-52b7-a7b6-c7e90e06ea4d', 'psych_philosophy', '情绪调节： Gross 过程模型与认知重评', 'psych_philosophy/self_emotion_regulation.md',
    'text/markdown', '.md', '7beb02c9aafaf7ada6537f9bf9faf6343ef22955035c8f10479ccc057d0ea085', decode('2320e68385e7bbaae8b083e88a82efbc9a2047726f737320e8bf87e7a88be6a8a1e59e8be4b88ee8aea4e79fa5e9878de8af840a0a4a616d65732047726f737320e68385e7bbaae8b083e88a82e8bf87e7a88be6a8a1e59e8befbc88e68c89e697b6e997b4e8bdb4e4ba94e7ad96e795a5efbc89efbc9a0a312e20e68385e5a283e98089e68ba9efbc9ae68ea5e8bf912fe59b9ee981bfe69f90e68385e5a283efbc88e98089e8b081e38081e58ebbe593aae38081e8b088e4bb80e4b988efbc89efbc9b0a322e20e68385e5a283e4bfaee6ada3efbc9ae694b9e58f98e68385e5a283e69cace8baabefbc88e8b083e695b4e58589e7babfe38081e68da2e5baa7e4bd8de38081e7baa6e5ae9ae8af9de9a298efbc89efbc9b0a332e20e6b3a8e6848fe58886e9858defbc9ae8bdace7a7bbe6b3a8e6848fefbc88e58886e5bf83efbc89e68896e4b893e6b3a8efbc88e6ada3e5bfb5e69ab4e99cb2efbc89efbc9b0a342e20e8aea4e79fa5e9878de8af84efbc88636f676e697469766520726561707072616973616cefbc89efbc9ae694b9e58f98e5afb9e68385e5a283e79a84e6848fe4b989e8a7a3e9878ae28094e28094e3808ce8bf99e4b88de698afe99288e5afb9e68891efbc8ce698afe4bb96e4bb8ae5a4a9e4b99fe7b4afe3808defbc9be694b9e58f98e8af84e4bbb7e58db3e694b9e58f98e68385e7bbaae58f8de5ba94efbc88e4b88ee68385e7bbaae79086e8aebae79a84e8af84e4bbb7e4b8ade4bb8be4b880e887b4efbc89efbc9b0a352e20e58f8de5ba94e8b083e88a82efbc9ae58f8de5ba94e5b7b2e4baa7e7949fe5908ee79a84e5b9b2e9a284e28094e28094e8a1a8e8bebee68a91e588b6efbc88e58e8be4bd8fe8a1a8e68385e5a3b0e99fb3efbc89e38081e6b7b1e591bce590b8e38081e8bf90e58aa8e9878ae694bee380820ae5ae9ee8af81e7bb93e8aebaefbc9a0a2d20e8aea4e79fa5e9878de8af84e698afe69c80e69c89e98082e5ba94e680a7e79a84e7ad96e795a5efbc9ae995bfe69c9fe4bdbfe794a8e88085e68a91e98381e784a6e89991e69bb4e4bd8ee38081e4babae99985e585b3e7b3bbe69bb4e5a5bde38081e7949fe79086e8b49fe88db7e69bb4e4bd8eefbc9b0a2d20e8a1a8e8bebee68a91e588b6e4bba3e4bbb7e9ab98efbc9ae995bfe69c9fe4bdbfe794a8e58d87e9ab98e4baa4e6849fe594a4e98692efbc88e58e8be8a1a8e68385e697b6e8a180e58e8be58d87e9ab98efbc89e38081e68d9fe5aeb3e8aeb0e5bf86efbc88e68a91e588b6e58da0e794a8e5b7a5e4bd9ce8aeb0e5bf86efbc89e38081e5afb9e696b9e6849fe79fa5e588b0e586b7e6bca0e28094e28094e3808ce68a91e588b6e4b88de6b688e5a4b1e68385e7bbaaefbc8ce58faae99a90e8978fe68385e7bbaae5b9b6e5a29ee58aa0e68890e69cace3808defbc9b0a2d20e68385e7bbaae6a087e6b3a8efbc88616666656374206c6162656c696e67efbc8c4c69656265726d616e20e6ada3e5bfb5e7a094e7a9b6efbc89efbc9ae7bb99e68385e7bbaae591bde5908defbc88e3808ce78eb0e59ca8e698afe784a6e89991efbc8ce6b7b7e69d82e5a4b1e69c9be3808defbc89e9998de4bd8ee69d8fe4bb81e6a0b8e6b4bbe8b783e38081e5a29ee5bcbae885b9e58685e4bea7e5898de9a29de58fb6e28094e28094e3808ce591bde5908de58db3e9a9afe69c8de3808defbc886e616d6520697420746f2074616d65206974efbc8c2053696567656cefbc89efbc9b0a2d205241494e20e6ada3e5bfb5e59b9be6ada5efbc8854617261204272616368202f204d61726320427261636b657474efbc89efbc9a5265636f676e697a65efbc88e8aea4e587baefbc89e28692416c6c6f77efbc88e58581e8aeb8e5ad98e59ca8efbc89e28692496e766573746967617465efbc88e68ea2e7b4a2e8baabe4bd93e6849fe58f97efbc89e286924e6f6e2d6964656e74696669636174696f6eefbc88e4b88de8aea4e5908ce3808ce68891e5be88e684a4e68092e3808de8808ce79c8be3808ce684a4e68092e587bae78eb0e3808defbc89efbc9b0a2d20e68ea5e7bab3e4b88ee689bfe8afbae79697e6b395efbc88414354efbc89efbc9ae4b88de4b88ee68385e7bbaae8bea9e8aebae68896e68ea8e5bc80efbc88e7bb8fe9aa8ce680a7e59b9ee981bfe69cace8baabe698afe997aee9a298efbc89efbc8ce5b8a6e79d80e68385e7bbaae5819ae4bbb7e580bce5afbce59091e79a84e4ba8be380820a0ae5ba94e794a8efbc9ae68385e7bbaae4b88ae69da5e697b6e7acace4b880e6ada5e591bde5908defbc88e3808ce68891e59ca8e7949fe6b094e3808defbc89e8808ce99d9ee58e8be588b6efbc9be9878de8af84e997aee58fa5e28094e28094e3808ce8bf99e4bbb6e4ba8be8bf98e69c89e588abe79a84e8a7a3e9878ae59097efbc9fe4ba94e5b9b4e5908ee8bf98e9878de8a681e59097efbc9fe5a682e69e9ce698afe69c8be58f8be98187e588b0e4bc9ae6808ee4b988e683b3efbc9fe3808defbc9be995bfe69c9fe7bb83e4b9a0e6ada3e5bfb5e68f90e9ab98e8a789e5af9fe5b8a6e5aebdefbc88e4bb8ee3808ce8a2abe68385e7bbaae58db7e8b5b0e3808de588b0e3808ce79c8be79d80e68385e7bbaae8bf87e5a283e3808defbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae68385e7bbaae698afe8bf87e7a88be8808ce99d9ee789b9e8b4a8efbc8ce8b083e88a82e782b9e59ca8e697b6e997b4e8bdb4e4b88ae58886e5b883e28094e28094e8b68ae697a9e79a84e5b9b2e9a284efbc88e9878de8af84efbc89e68890e69cace8b68ae4bd8ee69588e69e9ce8b68ae5a5bdefbc8ce8b68ae6999aefbc88e68a91e588b6efbc89e8b68ae6b688e88097efbc9be68385e7bbaae6a087e6b3a8e588a9e794a8e3808ce8afade8a8802de8beb9e7bc98e7b3bbe7bb9fe3808de9809ae8b7afefbc9ae794a8e7aca6e58fb7e58c96efbc88e5898de9a29de58fb6efbc89e8b083e588b6e79aaee5b182e4b88be58f8de5ba94efbc8ce68a8ae3808ce8a2abe68385e7bbaae68ea7e588b6e3808de694b9e4b8bae3808ce8a782e5af9fe68385e7bbaae3808defbc9be7ad96e795a5e697a0e7bb9de5afb9e5a5bde59d8fefbc8ce781b5e6b4bbe7bb84e59088efbc88726570657220746f7279efbc89e698afe68385e7bbaae8b083e88a82e883bde58a9be68c87e6a087efbc88e4b88ee5bf83e79086e5bcb9e680a7e6ada3e79bb8e585b3efbc89e380820a', 'hex'),
    2371, 943,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_emotion_regulation'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '8431a1aa-088a-57e9-8ddc-5f01169f0aa0', '2d54462c-93b4-540e-91b7-0d9850967552', '0372e649-56f2-52b7-a7b6-c7e90e06ea4d', 'psych_philosophy', 0, '自我认知·情绪调节： Gross 过程模型与认知重评',
    NULL, NULL, 0, 784,
    '# 情绪调节： Gross 过程模型与认知重评

James Gross 情绪调节过程模型（按时间轴五策略）：
1. 情境选择：接近/回避某情境（选谁、去哪、谈什么）；
2. 情境修正：改变情境本身（调整光线、换座位、约定话题）；
3. 注意分配：转移注意（分心）或专注（正念暴露）；
4. 认知重评（cognitive reappraisal）：改变对情境的意义解释——「这不是针对我，是他今天也累」；改变评价即改变情绪反应（与情绪理论的评价中介一致）；
5. 反应调节：反应已产生后的干预——表达抑制（压住表情声音）、深呼吸、运动释放。
实证结论：
- 认知重评是最有适应性的策略：长期使用者抑郁焦虑更低、人际关系更好、生理负荷更低；
- 表达抑制代价高：长期使用升高交感唤醒（压表情时血压升高）、损害记忆（抑制占用工作记忆）、对方感知到冷漠——「抑制不消失情绪，只隐藏情绪并增加成本」；
- 情绪标注（affect labeling，Lieberman 正念研究）：给情绪命名（「现在是焦虑，混杂失望」）降低杏仁核活跃、增强腹内侧前额叶——「命名即驯服」（name it to tame it， Siegel）；
- RAIN 正念四步（Tara Brach / Marc Brackett）：Recognize（认出）→Allow（允许存在）→Investigate（探索身体感受）→Non-identification（不认同「我很愤怒」而看「愤怒出现」）；
- 接纳与承诺疗法（ACT）：不与情绪辩论或推开（经验性回避本身是问题），带着情绪做价值导向的事。

应用：情绪上来时第一步命名（「我在生气」）而非压制；重评问句——「这件事还有别的解释吗？五年后还重要吗？如果是朋友遇到会怎么想？」；长期练习正念提高觉察带宽（从「被情绪卷走」到「看着情绪过境」）。', '# 情绪调节： Gross 过程模型与认知重评

James Gross 情绪调节过程模型（按时间轴五策略）：
1. 情境选择：接近/回避某情境（选谁、去哪、谈什么）；
2. 情境修正：改变情境本身（调整光线、换座位、约定话题）；
3. 注意分配：转移注意（分心）或专注（正念暴露）；
4. 认知重评（cognitive reappraisal）：改变对情境的意义解释——「这不是针对我，是他今天也累」；改变评价即改变情绪反应（与情绪理论的评价中介一致）；
5. 反应调节：反应已产生后的干预——表达抑制（压住表情声音）、深呼吸、运动释放。
实证结论：
- 认知重评是最有适应性的策略：长期使用者抑郁焦虑更低、人际关系更好、生理负荷更低；
- 表达抑制代价高：长期使用升高交感唤醒（压表情时血压升高）、损害记忆（抑制占用工作记忆）、对方感知到冷漠——「抑制不消失情绪，只隐藏情绪并增加成本」；
- 情绪标注（affect labeling，Lieberman 正念研究）：给情绪命名（「现在是焦虑，混杂失望」）降低杏仁核活跃、增强腹内侧前额叶——「命名即驯服」（name it to tame it， Siegel）；
- RAIN 正念四步（Tara Brach / Marc Brackett）：Recognize（认出）→Allow（允许存在）→Investigate（探索身体感受）→Non-identification（不认同「我很愤怒」而看「愤怒出现」）；
- 接纳与承诺疗法（ACT）：不与情绪辩论或推开（经验性回避本身是问题），带着情绪做价值导向的事。

应用：情绪上来时第一步命名（「我在生气」）而非压制；重评问句——「这件事还有别的解释吗？五年后还重要吗？如果是朋友遇到会怎么想？」；长期练习正念提高觉察带宽（从「被情绪卷走」到「看着情绪过境」）。
情绪调节 Gross 过程模型 认知重评 表达抑制 情绪标签 affect labeling RAIN 正念', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_emotion_regulation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '情绪调节', 'Gross', '过程模型', '认知重评', '表达抑制', '情绪标签', 'affect labeling', 'RAIN']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '293430de-fd78-5428-8cd2-2c37ae7504dc', '2d54462c-93b4-540e-91b7-0d9850967552', '0372e649-56f2-52b7-a7b6-c7e90e06ea4d', 'psych_philosophy', 1, '原理',
    NULL, NULL, 786, 943,
    '## 原理

原理：情绪是过程而非特质，调节点在时间轴上分布——越早的干预（重评）成本越低效果越好，越晚（抑制）越消耗；情绪标注利用「语言-边缘系统」通路：用符号化（前额叶）调制皮层下反应，把「被情绪控制」改为「观察情绪」；策略无绝对好坏，灵活组合（reper tory）是情绪调节能力指标（与心理弹性正相关）。', '## 原理

原理：情绪是过程而非特质，调节点在时间轴上分布——越早的干预（重评）成本越低效果越好，越晚（抑制）越消耗；情绪标注利用「语言-边缘系统」通路：用符号化（前额叶）调制皮层下反应，把「被情绪控制」改为「观察情绪」；策略无绝对好坏，灵活组合（reper tory）是情绪调节能力指标（与心理弹性正相关）。
情绪调节 Gross 过程模型 认知重评 表达抑制 情绪标签 affect labeling RAIN 正念', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_emotion_regulation',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '情绪调节', 'Gross', '过程模型', '认知重评', '表达抑制', '情绪标签', 'affect labeling', 'RAIN']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 压力管理：威胁 vs 挑战反应、恢复与成长
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '5251de72-3d24-59ba-bb7a-d752baba2bfc', 'psych_philosophy', 'REFERENCE', '压力管理：威胁 vs 挑战反应、恢复与成长', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    '2c3f01c750e30b52c82fadf5aa7db25ab72f63546ad62dbf0ba8515e0f4e5e4b', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_stress',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["压力管理", "Yerkes-Dodson", "威胁反应", "挑战反应", " Blascovich", "恢复", "睡眠", "运动", "PTG", "压力心态", "stress"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_stress'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    'a7747796-3dd6-5ac0-abca-f483ed48a478', '5251de72-3d24-59ba-bb7a-d752baba2bfc', 'psych_philosophy', '压力管理：威胁 vs 挑战反应、恢复与成长', 'psych_philosophy/self_stress.md',
    'text/markdown', '.md', '2c3f01c750e30b52c82fadf5aa7db25ab72f63546ad62dbf0ba8515e0f4e5e4b', decode('2320e58e8be58a9be7aea1e79086efbc9ae5a881e8838120767320e68c91e68898e58f8de5ba94e38081e681a2e5a48de4b88ee68890e995bf0a0ae58e8be58a9be79a84e7949fe79086e4b88ee8aea4e79fa5e69cbae588b6efbc9a0a2d20205965726b65732d446f64736f6e20e5ae9ae5be8befbc9ae594a4e98692e4b88ee7bba9e69588e59188e5809255e28094e28094e4b8ade7ad89e594a4e98692e69c80e4bc98efbc8ce8bf87e4bd8eefbc88e697a0e8818aefbc89e4b88ee8bf87e9ab98efbc88e68190e6858cefbc89e983bde68d9fe5aeb3e8a1a8e78eb0efbc9be4bbbbe58aa1e8b68ae5a48de69d82efbc8ce69c80e4bc98e594a4e98692e782b9e8b68ae4bd8eefbc9b0a2d20e5a881e883817673e68c91e68898e58f8de5ba94efbc88426c6173636f76696368efbc89efbc9ae5908ce4b880e58e8be58a9be6ba90efbc8ce8af84e4bcb0e4b8bae3808ce5a881e88381efbc88e58fafe883bde68d9fe5a4b1efbc89e3808de28692e5bf83e8a180e7aea1e4bf9de68aa4e6a8a1e5bc8fefbc88e5a496e591a8e998bbe58a9be58d87e38081e5bf83e8be93e587bae9878fe9998defbc89efbc9be8af84e4bcb0e4b8bae3808ce68c91e68898efbc88e58fafe5ba94e5afb9efbc89e3808de28692e9ab98e69588e6b3b5e8a180e6a8a1e5bc8fefbc88e5bf83e8be93e587bae9878fe58d87efbc89e28094e28094e8a1a8e78eb0e4b88ee7949fe79086e68c87e6a087e58fafe58cbae58886efbc9be3808ce9878de696b0e8af84e4bcb0e3808defbc88726561707072616973616cefbc9ae68a8ae5bf83e8b7b3e58aa0e9809fe8a7a3e9878ae4b8bae8baabe4bd93e58786e5a487e5b0b1e7bbaaefbc89e58fafe68a8ae5a881e88381e6a8a1e5bc8fe8bdace59091e68c91e68898e6a8a1e5bc8fefbc884a616d6965736f6e20e7a094e7a9b6efbc9ae6bc94e8aeb2e5898de9878de696b0e8af84e4bcb0e88085e79aaee8b4a8e98687e6a8a1e5bc8fe69bb4e581a5e5bab7e38081e8a1a8e78eb0e69bb4e5a5bdefbc89efbc9b0a2d20e58e8be58a9be58f8de5ba94e58886e69c9fefbc8853656c7965efbc89efbc9ae8ada6e8a789e28692e68ab5e68a97efbc88e995bfe69c9fe6b688e88097e8b584e6ba90efbc89e28692e88097e7abadefbc9be685a2e680a7e58e8be58a9be68d9fe5aeb3e6b5b7e9a9acefbc88e8aeb0e5bf86efbc89e38081e5898de9a29de58fb6efbc88e586b3e7ad96efbc89e28094e28094e3808ce58e8be58a9be4b88be58f98e7aca8e3808de69c89e7a59ee7bb8fe59fbae7a180efbc9b0a2d20e681a2e5a48de7b3bbe7bb9fefbc9ae589afe4baa4e6849fefbc88e694bee69dbee58f8de5ba94efbc89e99c80e8a681e4b8bbe58aa8e6bf80e6b4bbe28094e28094e6b7b1e591bce590b8efbc88e5bbb6e995bfe591bce6b094e588bae6bf80e8bfb7e8b5b0e7a59ee7bb8fefbc89e380812050726f6772657373697665206d7573636c652072656c61786174696f6ee38081e6ada3e5bfb5e38081e887aae784b6e68ea5e8a7a6efbc9b0a2d20e8bf90e58aa8efbc9ae69c80e8a2abe4bd8ee4bcb0e79a84e58e8be58a9be7bc93e586b2e599a8e28094e28094e69c89e6b0a7e8bf90e58aa8e9998de4bd8ee59fbae7a180e79aaee8b4a8e98687e38081e68f90e58d8742444e46e38081e68f90e4be9be3808ce58fafe68ea7e58e8be58a9be69ab4e99cb2e3808defbc88e58e8be58a9be68ea5e7a78de79a84e7949fe79086e7b1bbe6af94efbc89efbc9b0a2d20e79da1e79ca0efbc9ae58e8be58a9b2de79da1e79ca0e58f8ce59091e681b6e58c96efbc9be79da1e79ca0e589a5e5a4bae9a696e58588e68993e587bbe69d8fe4bb81e6a0b82de5898de9a29de58fb6e8bf9ee68ea5efbc88e68385e7bbaae588b9e8bda6e5a4b1e781b5efbc89efbc9b0a2d20e5889be4bca4e5908ee68890e995bfefbc88505447efbc8c546564657363686920262043616c686f756eefbc89efbc9ae983a8e58886e4babae59ca8e58db1e69cbae5908ee68aa5e5918ae585b3e7b3bbe6b7b1e58c96e38081e4b8aae4baba737472656e677468e58f91e78eb0e38081e4babae7949fe4bc98e58588e7baa7e9878de7bb84e28094e28094e4b88de698afe3808ce58f97e4bca4e69bb4e5a5bde3808defbc8ce8808ce698afe983a8e58886e4babae9809ae8bf87e68ca3e6898ee9878de5bbbae4ba86e69bb4e69c89e6848fe4b989e79a84e4bd93e7b3bbefbc9b0a2d20e7a4bee4bc9ae7bc93e586b2e69588e5ba94efbc9ae7a4bee4bc9ae694afe68c81e698afe58e8be58a9be69c80e5bcbae7bc93e586b2e58f98e9878fe4b98be4b880e28094e28094e3808ce79fa5e98193e69c89e4babae59ca8e59cbae3808de694b9e58f98e5a881e88381e8af84e4bcb0e69cace8baabefbc9b0a2d20e6848fe4b989e7bc93e586b2efbc884672616e6b6cefbc89efbc9ae79fa5e98193e4b8bae4bb80e4b988e8808ce6b4bbe79a84e4babae587a0e4b98ee883bde689bfe58f97e4bbbbe4bd95e4b880e7a78de6808ee6a0b7e6b4bbefbc88e5b0bce98787e8afade6ba90efbc89e28094e28094e6848fe4b989e68a8ae88ba6e99abee4bb8ee3808ce697a0e6848fe4b989e4bca4e5aeb3e3808de9878de69e84e4b8bae3808ce58fafe689bfe8bdbde79a84e4bba3e4bbb7e3808de380820a0ae5ba94e794a8efbc9ae9ab98e58e8be4ba8be4bbb6e5898de5819ae3808ce9878de696b0e8af84e4bcb0e3808de78bace799bdefbc88e3808ce5bf83e8b7b3e58aa0e9809fe698afe8baabe4bd93e59ca8e7bb99e68891e4be9be883bde3808defbc89efbc9be685a2e680a7e58e8be58a9be69c9fe58588e4bf9de79da1e79ca0e4b88ee8bf90e58aa8e5ba95e7babfefbc88e7949fe79086e59cb0e59fbae58588e4ba8ee5bf83e79086e68a80e5b7a7efbc89efbc9be580bee8af89e697b6e6988ee7a1aee3808ce68891e99c80e8a681e8a2abe590ace8a781e3808de68896e3808ce68891e99c80e8a681e5bbbae8aeaee3808defbc9be58db1e69cbae5908ee4b9a6e58699e58f99e4ba8befbc8850656e6e6562616b657220e8a1a8e8bebee680a7e58699e4bd9cefbc9ae8bf9ee7bbade587a0e5a4a9e4b9a6e58699e5889be4bca4e7bb8fe58e86e4bf83e8bf9be695b4e59088efbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae58e8be58a9be58f8de5ba94e6a8a1e5bc8fe794b1e8aea4e79fa5e8af84e4bcb0e586b3e5ae9aefbc88e5889de7baa7e8af84e4bcb0efbc9ae5a881e883812fe68c91e68898efbc9be6aca1e7baa7e8af84e4bcb0efbc9ae8b584e6ba90e5a49fe4b88de5a49fefbc89efbc8ce8af84e4bcb0e58fafe8aeade7bb83e28094e28094e5908ce4b880e588bae6bf80e4b88be4b88de5908ce8af84e4bcb0e4baa7e7949fe4b88de5908ce7949fe79086e6a8a1e5bc8fe4b88ee8a1a8e78eb0efbc9be681a2e5a48de698afe4b8bbe58aa8e8bf87e7a88be8808ce99d9ee8a2abe58aa8e4bc91e681afefbc9be6848fe4b989e698afe7bb88e69e81e7bc93e586b2e28094e28094e5ae83e694b9e58f98e4ba8be4bbb6e59ca8e4babae7949fe58f99e4ba8be4b8ade79a84e4bd8de7bdaeefbc8ce4bb8ee8808ce694b9e58f98e585b6e5bf83e79086e9878de9878fe380820a', 'hex'),
    2659, 1007,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_stress'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'f4f45c57-9e96-56ab-acad-aa07e5b26e9a', 'a7747796-3dd6-5ac0-abca-f483ed48a478', '5251de72-3d24-59ba-bb7a-d752baba2bfc', 'psych_philosophy', 0, '自我认知·压力管理：威胁 vs 挑战反应、恢复与成长',
    NULL, NULL, 0, 881,
    '# 压力管理：威胁 vs 挑战反应、恢复与成长

压力的生理与认知机制：
-  Yerkes-Dodson 定律：唤醒与绩效呈倒U——中等唤醒最优，过低（无聊）与过高（恐慌）都损害表现；任务越复杂，最优唤醒点越低；
- 威胁vs挑战反应（Blascovich）：同一压力源，评估为「威胁（可能损失）」→心血管保护模式（外周阻力升、心输出量降）；评估为「挑战（可应对）」→高效泵血模式（心输出量升）——表现与生理指标可区分；「重新评估」（reappraisal：把心跳加速解释为身体准备就绪）可把威胁模式转向挑战模式（Jamieson 研究：演讲前重新评估者皮质醇模式更健康、表现更好）；
- 压力反应分期（Selye）：警觉→抵抗（长期消耗资源）→耗竭；慢性压力损害海马（记忆）、前额叶（决策）——「压力下变笨」有神经基础；
- 恢复系统：副交感（放松反应）需要主动激活——深呼吸（延长呼气刺激迷走神经）、 Progressive muscle relaxation、正念、自然接触；
- 运动：最被低估的压力缓冲器——有氧运动降低基础皮质醇、提升BDNF、提供「可控压力暴露」（压力接种的生理类比）；
- 睡眠：压力-睡眠双向恶化；睡眠剥夺首先打击杏仁核-前额叶连接（情绪刹车失灵）；
- 创伤后成长（PTG，Tedeschi & Calhoun）：部分人在危机后报告关系深化、个人strength发现、人生优先级重组——不是「受伤更好」，而是部分人通过挣扎重建了更有意义的体系；
- 社会缓冲效应：社会支持是压力最强缓冲变量之一——「知道有人在场」改变威胁评估本身；
- 意义缓冲（Frankl）：知道为什么而活的人几乎能承受任何一种怎样活（尼采语源）——意义把苦难从「无意义伤害」重构为「可承载的代价」。

应用：高压事件前做「重新评估」独白（「心跳加速是身体在给我供能」）；慢性压力期先保睡眠与运动底线（生理地基先于心理技巧）；倾诉时明确「我需要被听见」或「我需要建议」；危机后书写叙事（Pennebaker 表达性写作：连续几天书写创伤经历促进整合）。', '# 压力管理：威胁 vs 挑战反应、恢复与成长

压力的生理与认知机制：
-  Yerkes-Dodson 定律：唤醒与绩效呈倒U——中等唤醒最优，过低（无聊）与过高（恐慌）都损害表现；任务越复杂，最优唤醒点越低；
- 威胁vs挑战反应（Blascovich）：同一压力源，评估为「威胁（可能损失）」→心血管保护模式（外周阻力升、心输出量降）；评估为「挑战（可应对）」→高效泵血模式（心输出量升）——表现与生理指标可区分；「重新评估」（reappraisal：把心跳加速解释为身体准备就绪）可把威胁模式转向挑战模式（Jamieson 研究：演讲前重新评估者皮质醇模式更健康、表现更好）；
- 压力反应分期（Selye）：警觉→抵抗（长期消耗资源）→耗竭；慢性压力损害海马（记忆）、前额叶（决策）——「压力下变笨」有神经基础；
- 恢复系统：副交感（放松反应）需要主动激活——深呼吸（延长呼气刺激迷走神经）、 Progressive muscle relaxation、正念、自然接触；
- 运动：最被低估的压力缓冲器——有氧运动降低基础皮质醇、提升BDNF、提供「可控压力暴露」（压力接种的生理类比）；
- 睡眠：压力-睡眠双向恶化；睡眠剥夺首先打击杏仁核-前额叶连接（情绪刹车失灵）；
- 创伤后成长（PTG，Tedeschi & Calhoun）：部分人在危机后报告关系深化、个人strength发现、人生优先级重组——不是「受伤更好」，而是部分人通过挣扎重建了更有意义的体系；
- 社会缓冲效应：社会支持是压力最强缓冲变量之一——「知道有人在场」改变威胁评估本身；
- 意义缓冲（Frankl）：知道为什么而活的人几乎能承受任何一种怎样活（尼采语源）——意义把苦难从「无意义伤害」重构为「可承载的代价」。

应用：高压事件前做「重新评估」独白（「心跳加速是身体在给我供能」）；慢性压力期先保睡眠与运动底线（生理地基先于心理技巧）；倾诉时明确「我需要被听见」或「我需要建议」；危机后书写叙事（Pennebaker 表达性写作：连续几天书写创伤经历促进整合）。
压力管理 Yerkes-Dodson 威胁反应 挑战反应  Blascovich 恢复 睡眠 运动 PTG 压力心态 stress', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_stress',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '压力管理', 'Yerkes-Dodson', '威胁反应', '挑战反应', ' Blascovich', '恢复', '睡眠', '运动']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '80c578a5-9032-516f-b277-6bbd6e32abd2', 'a7747796-3dd6-5ac0-abca-f483ed48a478', '5251de72-3d24-59ba-bb7a-d752baba2bfc', 'psych_philosophy', 1, '原理',
    NULL, NULL, 883, 1007,
    '## 原理

原理：压力反应模式由认知评估决定（初级评估：威胁/挑战；次级评估：资源够不够），评估可训练——同一刺激下不同评估产生不同生理模式与表现；恢复是主动过程而非被动休息；意义是终极缓冲——它改变事件在人生叙事中的位置，从而改变其心理重量。', '## 原理

原理：压力反应模式由认知评估决定（初级评估：威胁/挑战；次级评估：资源够不够），评估可训练——同一刺激下不同评估产生不同生理模式与表现；恢复是主动过程而非被动休息；意义是终极缓冲——它改变事件在人生叙事中的位置，从而改变其心理重量。
压力管理 Yerkes-Dodson 威胁反应 挑战反应  Blascovich 恢复 睡眠 运动 PTG 压力心态 stress', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_stress',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '压力管理', 'Yerkes-Dodson', '威胁反应', '挑战反应', ' Blascovich', '恢复', '睡眠', '运动']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 成长型思维：能力可塑与「尚未」的力量
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '4c23e8be-4e7e-5906-885f-53f3dd2bda22', 'psych_philosophy', 'REFERENCE', '成长型思维：能力可塑与「尚未」的力量', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    'e4e945ecc1549be8d21bb09cf8753c7b38e539ea536cf679f2aa94e0fd30c355', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_growth_mindset',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["成长型思维", "固定型思维", "Dweck", "尚未", "not yet", "过程表扬", "能力增长观", "growth mindset"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_growth_mindset'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '166a1fb1-daf7-59a4-8e6e-cb7a4654aa1b', '4c23e8be-4e7e-5906-885f-53f3dd2bda22', 'psych_philosophy', '成长型思维：能力可塑与「尚未」的力量', 'psych_philosophy/self_growth_mindset.md',
    'text/markdown', '.md', 'e4e945ecc1549be8d21bb09cf8753c7b38e539ea536cf679f2aa94e0fd30c355', decode('2320e68890e995bfe59e8be6809de7bbb4efbc9ae883bde58a9be58fafe5a191e4b88ee3808ce5b09ae69caae3808de79a84e58a9be9878f0a0ae58da1e7bd97e5b094c2b7e5beb7e5858befbc884361726f6c20447765636befbc89e58685e99a90e883bde58a9be79086e8aebaefbc9a0a2d20e59bbae5ae9ae59e8be6809de7bbb4efbc886669786564206d696e64736574efbc89efbc9ae883bde58a9be698afe59bbae5ae9ae5ae9ee4bd93e28094e28094e5a4b1e8b4a5efbc9de883bde58a9be4b88de8b6b3e79a84e8af81e6988ee28692e59b9ee981bfe68c91e68898efbc88e4bf9de68aa4e5bda2e8b1a1efbc89e38081e78aafe99499e5908ee7be9ee880bbe38081e4bb96e4babae68890e58a9fe69e84e68890e5a881e88381efbc9b0a2d20e68890e995bfe59e8be6809de7bbb4efbc8867726f777468206d696e64736574efbc89efbc9ae883bde58a9be58fafe9809ae8bf87e58aaae58a9be4b88ee7ad96e795a5e58f91e5b195e28094e28094e5a4b1e8b4a5efbc9de4bfa1e681afefbc88e696b9e6b395e4b88de5afb92fe58aaae58a9be4b88de5a49fefbc89e28692e99da2e5afb9e68c91e68898e38081e4bb8ee689b9e8af84e4b8ade5ada6e4b9a0e38081e4bb96e4babae68890e58a9fe68f90e4be9be4bfa1e681afefbc9b0ae7bb8fe585b8e5ae9ee9aa8cefbc9a0a2d20e8a1a8e689ace7a094e7a9b6efbc884d75656c6c6572202620447765636b2031393836efbc89efbc9ae8a2abe8a1a8e689ace3808ce881aae6988ee3808de79a84e5ada9e5ad90efbc88e883bde58a9be5bd92e59ba0efbc89e5908ee98187e99abee9a298e69bb4e69893e694bee5bc83e38081e68890e7bba9e4b88be9998de38081e69bb4e5b091e4baabe58f97e68c91e68898efbc9be8a2abe8a1a8e689ace3808ce58aaae58a9be3808de79a84e5ada9e5ad90efbc88e8bf87e7a88be5bd92e59ba0efbc89e59d9ae68c81e69bb4e4b985e38081e68f90e58d87e69bb4e5a4a7efbc9b0a2d20e5a4a7e88491e58fafe5a191e680a7e69599e882b2efbc88426c61636b77656c6c2f447765636befbc89efbc9ae5918ae8af89e5ada6e7949fe3808ce5a4a7e88491e5838fe8828ce88289efbc8ce7bb83e4b9a0e4bc9ae694b9e58f98e3808de28094e28094e4b8ade69c9fe4b883e5b9b4e7baa7e5ada6e7949fe79a84e695b0e5ada6e68890e7bba9e69bb2e7babfe59ca8e68890e995bfe59e8be7bb84e681a2e5a48de4b88ae58d87efbc8ce59bbae5ae9ae59e8be7bb84e68c81e7bbade4b88be6bb91efbc9be69588e5ba94e7bca9e5b08fe4ba86e68890e7bba9e5b7aee8b79defbc9b0a2d20e3808ce5b09ae69caae3808defbc886e6f7420796574efbc89efbc9ae68890e7bba9e5b7aee79a84e5ada6e7949fe5ada6e588b0e3808ce68891e8bf98e6b2a1e5ada6e4bc9ae3808de8808ce99d9ee3808ce68891e5ada6e4b88de4bc9ae3808de28094e28094e68a8ae8af84e4bbb7e4bb8ee8baabe4bbbdefbc88e68891e698afe8b081efbc89e8bdace4b8bae8bf87e7a88befbc88e68891e59ca8e593aaefbc89efbc9b0ae689b9e8af84e4b88ee58f8de9a688e79a84e58f8de5ba94e5b7aee5bc82efbc9ae59bbae5ae9ae59e8be68a8ae689b9e8af84e8a7a3e8afbbe4b8bae4babae8baabe590a6e5ae9aefbc88e998b2e5bea12fe590a6e8aea4efbc89efbc8ce68890e995bfe59e8be8a7a3e8afbbe4b8bae694b9e8bf9be4bfa1e681afefbc88e590b8e694b62fe5ba94e794a8efbc89efbc9b0ae8afafe58cbae4b88ee689b9e8af84efbc9a0a2d20e68890e995bfe59e8be6809de7bbb4e4b88de698afe3808ce58faae8a681e58aaae58a9be5b0b1e8a18ce3808de28094e28094e58aaae58a9be99c80e8a681e7ad96e795a5e4b88ee5b8aee58aa9efbc8ce58d95e7baafe58aaae58a9be58f99e4ba8be58fafe883bde8b4a3e5a487e8b4abe59bb0e5ada6e7949fefbc9b0a2d20e5a4a7e6a0b7e69cace5b9b2e9a284e5a48de588b6e69588e5ba94e9878fe5818fe5b08fefbc88e5ada6e6a0a1e78eafe5a283e4b88b302e31e58886e695b0e9878fe7baa7efbc89efbc8ce4bd86e3808ce6809de7bbb4e382bbe38383e38388e698afe68385e5a283e8a7a6e58f91e79a84e3808de28094e28094e4babae6b7b7e59088e4b8a4e7a78de6809de7bbb4efbc8ce585b3e994aee59ca8e4ba8ee8af86e588abe887aae5b7b1e4bd95e697b6e6bb91e585a5e59bbae5ae9ae59e8befbc88205369736b20e7ad89e58583e58886e69e90e79a84e78eb0e5ae9ee7bb93e8aebaefbc89efbc9b0a2d20e8a1a8e689ace79a84e6ada3e7a1aee794a8e6b395efbc9ae8a1a8e689ace8bf87e7a88be38081e7ad96e795a5e38081e98089e68ba9efbc88e3808ce4bda0e4bbace98089e4ba86e4b88de5908ce79a84e8b083e7a094e696b9e6b395e3808defbc89efbc8ce4b88de8a1a8e689ace789b9e8b4a8efbc88e3808ce4bda0e79c9fe698afe695b0e5ada6e5a4a9e6898de3808defbc89e380820a0ae5ba94e794a8efbc9ae68a8ae3808ce68891e4b88de69385e995bf58e3808de694b9e58699e4b8bae3808ce68891e8bf98e6b2a1e68e8ce68fa158efbc8ce58da1e59ca8e593aae4b880e6ada5e3808defbc9be981ade98187e5a4b1e8b4a5e5908ee5bcbae588b6e5a48de79b98e3808ce7ad96e795a5e593aae9878ce58fafe8b083e3808defbc9be8a1a8e689ace887aae5b7b1e4b88ee4bb96e4babae697b6e794a8e8bf87e7a88be8afade8a880efbc9be8ada6e68395e3808ce5a4a9e8b58be58f99e4ba8be3808de5afb9e887aae68891e8aebee99990e79a84e99a90e5bda2e68e88e69d83e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae58685e99a90e79086e8aebae586b3e5ae9ae79baee6a087e58f96e59091e28094e28094e8a1a8e78eb0e79baee6a087efbc88e8af81e6988ee883bde58a9befbc89e4bdbfe5a4b1e8b4a53de887aae68891e590a6e5ae9ae28692e59b9ee981bfefbc9be68e8ce68fa1e79baee6a087efbc88e58f91e5b195e883bde58a9befbc89e4bdbfe5a4b1e8b4a53de4bfa1e681afe28692e99da2e5afb9efbc9be5bd92e59ba0e696b9e5bc8fefbc88e883bde58a9b2fe58aaae58a9b2fe7ad96e795a52fe8bf90e6b094efbc89e698afe58aa8e69cbae79a84e8aea4e79fa5e69ea2e7babdefbc8ce68890e995bfe59e8be6809de7bbb4e69cace8b4a8e698afe3808ce68a8ae5a4b1e8b4a5e4bb8ee8baabe4bbbde588a4e586b3e694b9e58699e4b8bae8bf87e7a88be58f8de9a688e3808de79a84e8a7a3e9878ae7b3bbe7bb9fefbc9be6809de7bbb4e6a8a1e5bc8fe58fafe8a2abe78eafe5a283e4b88ee8afade8a880e5a191e980a0efbc88e68385e5a283e680a7e38081e58fafe8aeade7bb83efbc89e380820a', 'hex'),
    2479, 920,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_growth_mindset'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'bad9e81b-4815-5791-9e9c-30ccad7c8dd9', '166a1fb1-daf7-59a4-8e6e-cb7a4654aa1b', '4c23e8be-4e7e-5906-885f-53f3dd2bda22', 'psych_philosophy', 0, '自我认知·成长型思维：能力可塑与「尚未」的力量',
    NULL, NULL, 0, 773,
    '# 成长型思维：能力可塑与「尚未」的力量

卡罗尔·德克（Carol Dweck）内隐能力理论：
- 固定型思维（fixed mindset）：能力是固定实体——失败＝能力不足的证明→回避挑战（保护形象）、犯错后羞耻、他人成功构成威胁；
- 成长型思维（growth mindset）：能力可通过努力与策略发展——失败＝信息（方法不对/努力不够）→面对挑战、从批评中学习、他人成功提供信息；
经典实验：
- 表扬研究（Mueller & Dweck 1986）：被表扬「聪明」的孩子（能力归因）后遇难题更易放弃、成绩下降、更少享受挑战；被表扬「努力」的孩子（过程归因）坚持更久、提升更大；
- 大脑可塑性教育（Blackwell/Dweck）：告诉学生「大脑像肌肉，练习会改变」——中期七年级学生的数学成绩曲线在成长型组恢复上升，固定型组持续下滑；效应缩小了成绩差距；
- 「尚未」（not yet）：成绩差的学生学到「我还没学会」而非「我学不会」——把评价从身份（我是谁）转为过程（我在哪）；
批评与反馈的反应差异：固定型把批评解读为人身否定（防御/否认），成长型解读为改进信息（吸收/应用）；
误区与批评：
- 成长型思维不是「只要努力就行」——努力需要策略与帮助，单纯努力叙事可能责备贫困学生；
- 大样本干预复制效应量偏小（学校环境下0.1分数量级），但「思维セット是情境触发的」——人混合两种思维，关键在于识别自己何时滑入固定型（ Sisk 等元分析的现实结论）；
- 表扬的正确用法：表扬过程、策略、选择（「你们选了不同的调研方法」），不表扬特质（「你真是数学天才」）。

应用：把「我不擅长X」改写为「我还没掌握X，卡在哪一步」；遭遇失败后强制复盘「策略哪里可调」；表扬自己与他人时用过程语言；警惕「天赋叙事」对自我设限的隐形授权。', '# 成长型思维：能力可塑与「尚未」的力量

卡罗尔·德克（Carol Dweck）内隐能力理论：
- 固定型思维（fixed mindset）：能力是固定实体——失败＝能力不足的证明→回避挑战（保护形象）、犯错后羞耻、他人成功构成威胁；
- 成长型思维（growth mindset）：能力可通过努力与策略发展——失败＝信息（方法不对/努力不够）→面对挑战、从批评中学习、他人成功提供信息；
经典实验：
- 表扬研究（Mueller & Dweck 1986）：被表扬「聪明」的孩子（能力归因）后遇难题更易放弃、成绩下降、更少享受挑战；被表扬「努力」的孩子（过程归因）坚持更久、提升更大；
- 大脑可塑性教育（Blackwell/Dweck）：告诉学生「大脑像肌肉，练习会改变」——中期七年级学生的数学成绩曲线在成长型组恢复上升，固定型组持续下滑；效应缩小了成绩差距；
- 「尚未」（not yet）：成绩差的学生学到「我还没学会」而非「我学不会」——把评价从身份（我是谁）转为过程（我在哪）；
批评与反馈的反应差异：固定型把批评解读为人身否定（防御/否认），成长型解读为改进信息（吸收/应用）；
误区与批评：
- 成长型思维不是「只要努力就行」——努力需要策略与帮助，单纯努力叙事可能责备贫困学生；
- 大样本干预复制效应量偏小（学校环境下0.1分数量级），但「思维セット是情境触发的」——人混合两种思维，关键在于识别自己何时滑入固定型（ Sisk 等元分析的现实结论）；
- 表扬的正确用法：表扬过程、策略、选择（「你们选了不同的调研方法」），不表扬特质（「你真是数学天才」）。

应用：把「我不擅长X」改写为「我还没掌握X，卡在哪一步」；遭遇失败后强制复盘「策略哪里可调」；表扬自己与他人时用过程语言；警惕「天赋叙事」对自我设限的隐形授权。
成长型思维 固定型思维 Dweck 尚未 not yet 过程表扬 能力增长观 growth mindset', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_growth_mindset',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '成长型思维', '固定型思维', 'Dweck', '尚未', 'not yet', '过程表扬', '能力增长观', 'growth mindset']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'd73ad74e-f9b4-5dc8-acdc-109f63fc0830', '166a1fb1-daf7-59a4-8e6e-cb7a4654aa1b', '4c23e8be-4e7e-5906-885f-53f3dd2bda22', 'psych_philosophy', 1, '原理',
    NULL, NULL, 775, 920,
    '## 原理

原理：内隐理论决定目标取向——表现目标（证明能力）使失败=自我否定→回避；掌握目标（发展能力）使失败=信息→面对；归因方式（能力/努力/策略/运气）是动机的认知枢纽，成长型思维本质是「把失败从身份判决改写为过程反馈」的解释系统；思维模式可被环境与语言塑造（情境性、可训练）。', '## 原理

原理：内隐理论决定目标取向——表现目标（证明能力）使失败=自我否定→回避；掌握目标（发展能力）使失败=信息→面对；归因方式（能力/努力/策略/运气）是动机的认知枢纽，成长型思维本质是「把失败从身份判决改写为过程反馈」的解释系统；思维模式可被环境与语言塑造（情境性、可训练）。
成长型思维 固定型思维 Dweck 尚未 not yet 过程表扬 能力增长观 growth mindset', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_growth_mindset',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '成长型思维', '固定型思维', 'Dweck', '尚未', 'not yet', '过程表扬', '能力增长观', 'growth mindset']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 自我边界与课题分离：谁的课题谁负责
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '5b6ecd17-0f72-503a-969c-cbcb2fd08203', 'psych_philosophy', 'REFERENCE', '自我边界与课题分离：谁的课题谁负责', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    'fa4563c50bcc9382d6febd72c6b5f13a4fc444d4c4a215ca1c85edd4467c9cc8', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_boundaries',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["课题分离", "阿德勒", "自我边界", "讨好型", "讨好", "assertive", "DESC", "边界练习", "separation of tasks"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_boundaries'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '135e382f-4a3c-55fe-8e15-8165f6784dac', '5b6ecd17-0f72-503a-969c-cbcb2fd08203', 'psych_philosophy', '自我边界与课题分离：谁的课题谁负责', 'psych_philosophy/self_boundaries.md',
    'text/markdown', '.md', 'fa4563c50bcc9382d6febd72c6b5f13a4fc444d4c4a215ca1c85edd4467c9cc8', decode('2320e887aae68891e8beb9e7958ce4b88ee8afbee9a298e58886e7a6bbefbc9ae8b081e79a84e8afbee9a298e8b081e8b49fe8b4a30a0ae998bfe5beb7e58b92e4b8aae4bd93e5bf83e79086e5ada6e6a0b8e5bf83e5ae9ee8b7b5e3808ce8afbee9a298e58886e7a6bbe3808defbc9ae58cbae58886e3808ce8bf99e698afe8b081e79a84e8afbee9a298e3808de28094e28094e588a4e696ade6a087e58786efbc9ae69f90e7a78de98089e68ba9e5b8a6e69da5e79a84e7bb93e69e9ce69c80e7bb88e794b1e8b081e689bfe68b85e38081e794b1e8b081e99da2e5afb9e38082e588abe4babae79a84e8af84e4bbb7e698afe588abe4babae79a84e8afbee9a298efbc9be68891e79a84e8a18ce58aa8e698afe68891e79a84e8afbee9a298e38082e5b9b2e6b689e588abe4babae79a84e8afbee9a298efbc88e5bcbae58aa0e69c9fe5be85e38081e69bbfe4babae689bfe68b85efbc89e4b88ee8aea9e588abe4babae5b9b2e6b689e887aae5b7b1e79a84e8afbee9a298efbc88e8bf87e5baa6e59ca8e6848fe8af84e4bbb7e38081e68a8ae4babae7949fe5a496e58c85efbc89e983bde698afe4babae99985e691a9e693a6e4b98be6ba90e38082e3808ce58886e7a6bbe8afbee9a298e4b88de698afe4babae99985e585b3e7b3bbe79a84e8b5b7e782b9efbc8ce8808ce698afe7bb88e782b9e3808de28094e28094e58588e58886e6b885efbc8ce5868de98089e68ba9e5a682e4bd95e8bf9ee68ea5e380820ae887aae68891e8beb9e7958ce79a84e5bf83e79086e58a9fe883bdefbc9ae5ae9ae4b989e3808ce68891e4bb8ee593aae9878ce7bb93e69d9fe38081e588abe4babae4bb8ee593aae9878ce5bc80e5a78be3808defbc9be8beb9e7958ce6b885e699b0e88085e6898de883bde7bb99e587bae79c9fe5ae9ee689bfe8afbaefbc88e3808ce684bfe6848fe3808de587bae4ba8ee98089e68ba9e8808ce99d9ee5bcbae8bfabefbc89e380820ae8aea8e5a5bde6a8a1e5bc8fefbc886661776eefbc8ce5889be4bca4e58f8de5ba94e7acace59b9be7a78defbc9ae688982fe980832fe583b52fe8aea8e5a5bdefbc89efbc9ae794a8e58f96e682a6e68da2e58f96e5ae89e585a8e4b88ee8a2abe68ea5e7bab3efbc9be6a0b9e6ba90e5b8b8e4b8bae3808ce586b2e7aa813de58db1e999a9e3808de79a84e697a9e69c9fe7bb8fe9aa8cefbc9be4bba3e4bbb7efbc9ae79c9fe5ae9ee99c80e6b182e995bfe69c9fe4b88de58fafe8a781e2869220726573656e746d656e7420e7b4afe7a7afe28692e7aa81e784b6e696ade8a382e68896e685a2e680a7e88097e7abade380820a20417373657274697665efbc88e887aae4bfa12fe59d9ae5ae9aefbc89e8aeade7bb83e28094e2809444455343e8849ae69cacefbc9a0a2d2044204465736372696265efbc9ae68f8fe8bfb0e4ba8be5ae9eefbc88e3808ce8bf99e591a8e7acace4b889e6aca1e4b8b4e697b6e58aa0e4bbbbe58aa1e3808defbc89efbc9b0a2d20452045787072657373efbc9ae8a1a8e8bebee6849fe58f97e4b88ee5bdb1e5938defbc88e3808ce68891e79a84e58aa0e78fade8aea1e58892e8a2abe68993e4b9b1efbc8ce6af94e8be83e784a6e89991e3808defbc89efbc9b0a2d20532053706563696679efbc9ae68f90e587bae585b7e4bd93e8afb7e6b182efbc88e3808ce4b88be6aca1e8afb7e59ca8e591a8e4b880e5898de5918ae79fa5efbc8ce5a5bde59097efbc9fe3808defbc89efbc9b0a2d204320436f6e73657175656e6365efbc9ae8afb4e6988ee7bb93e69e9cefbc88e5afb9e58f8ce696b9e79a84e5bdb1e5938defbc8ce58c85e68bace4b88de6bba1e8b6b3e697b6e79a84e887aae784b6e7bb93e69e9cefbc89e380820ae59d9ae5ae9ae8808ce4b88de694bbe587bbefbc9ae99fb3e9878fe5b9b3e7a8b3e38081e4b88de98193e6ad89e5bc8fe8a1a8e8bebeefbc88e3808ce68ab1e6ad89e68891e58fafe883bde4b88de8afa5e8afb4efbc8ce4bd86e698afe280a6e280a6e3808de588a0e68e89e5898de7bc80efbc89e38081e9878de5a48de7ab8be59cbaefbc882062726f6b656e207265636f726420e68a80e69cafefbc9ae5b9b3e99d99e5a48de8afbbe8afb7e6b182efbc8ce4b88de8a2abe5b8a6e7a6bbe4b8bbe9a298efbc89e380820ae8beb9e7958ce7bb83e4b9a0e998b6e6a2afefbc9ae4bb8ee4bd8ee9a38ee999a9e68b92e7bb9de5bc80e5a78befbc88e68ea8e99480e38081e9a1bae6898be4b98be58ab3efbc89e28692e4b8ade7ad89efbc88e9a29de5a496e8afb7e6b182efbc89e28692e9ab98efbc88e6a0b8e5bf83e585b3e7b3bbe4b8ade79a84e8b68ae7958cefbc89efbc9be6af8fe6aca1e7bb83e4b9a0e5908ee8aeb0e5bd95e3808ce9a284e683b3e79a84e781bee99abe7673e5ae9ee99985e7bb93e69e9ce3808de28094e28094e9a284e69c9fe6a0a1e6ada3e380820a0ae5ba94e794a8efbc9ae8a2abe8afb7e6b182e697b6e58588e8afb4e3808ce68891e79c8be4b880e4b88be5ae89e68e92e3808de7bb99e887aae5b7b1e6a380e69fa5e697b6e997b4efbc88e8aea8e5a5bde683afe680a7e99c80e8a681e5bbb6e8bf9fe997b4e99a94efbc89efbc9be58cbae58886e3808ce68891e683b3e5b8aee3808de4b88ee3808ce68891e68095e68b92e7bb9de3808defbc9be5afb9e696b9e59091e4bda0e580bee58092e68385e7bbaae697b6e9bb98e997aee3808ce8bf99e698afe8b081e79a84e8afbee9a298e3808de28094e28094e999aae4bcb4e4bd86e4b88de68ea5e7aea1e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae8afbee9a298e58886e7a6bbe58887e696ade3808ce4bb96e4babae8af84e4bbb73de68891e79a84e4bbb7e580bce3808de79a84e887aae58aa8e58c96e993bee69da1efbc8ce68a8ae8af84e4bbb7e69d83e694b6e59b9eefbc88e58685e68ea7e782b9efbc89efbc9be8aea8e5a5bde79a84e5bcbae58c96e69cbae588b6e698afe8b49fe5bcbae58c96efbc88e586b2e7aa81e6b688e5a4b13de5ae89e585a8efbc89efbc8ce69585e99c80e8a681e3808ce5bbb6e8bf9f2de69ab4e99cb22de9a284e69c9fe6a0a1e6ada3e3808de79a84e69ab4e99cb2e7bb83e4b9a0e68993e7a0b4efbc9be59d9ae5ae9ae8a1a8e8bebee9998de4bd8ee5afb9e696b9e79a84e4b88de7a1aee5ae9ae680a7efbc88e6988ee7a1aee8a784e58899e5878fe5b091e8af95e68ea2efbc89efbc8ce995bfe69c9fe58f8de8808ce5a29ee58aa0e5b08ae9878de28094e28094e8beb9e7958ce79a84e58d9ae5bc88e8aebaefbc9ae58fafe9a284e6b58be79a84e59d9ae5ae9ae6af94e6b3a2e58aa8e79a84e59684e889afe5bbbae7ab8be69bb4e7a8b3e79a84e59088e4bd9ce59d87e8a1a1e380820a', 'hex'),
    2477, 911,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_boundaries'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '80b66266-10ce-52d7-8d17-c902ceeb2e49', '135e382f-4a3c-55fe-8e15-8165f6784dac', '5b6ecd17-0f72-503a-969c-cbcb2fd08203', 'psych_philosophy', 0, '自我认知·自我边界与课题分离：谁的课题谁负责',
    NULL, NULL, 0, 755,
    '# 自我边界与课题分离：谁的课题谁负责

阿德勒个体心理学核心实践「课题分离」：区分「这是谁的课题」——判断标准：某种选择带来的结果最终由谁承担、由谁面对。别人的评价是别人的课题；我的行动是我的课题。干涉别人的课题（强加期待、替人承担）与让别人干涉自己的课题（过度在意评价、把人生外包）都是人际摩擦之源。「分离课题不是人际关系的起点，而是终点」——先分清，再选择如何连接。
自我边界的心理功能：定义「我从哪里结束、别人从哪里开始」；边界清晰者才能给出真实承诺（「愿意」出于选择而非强迫）。
讨好模式（fawn，创伤反应第四种：战/逃/僵/讨好）：用取悦换取安全与被接纳；根源常为「冲突=危险」的早期经验；代价：真实需求长期不可见→ resentment 累积→突然断裂或慢性耗竭。
 Assertive（自信/坚定）训练——DESC脚本：
- D Describe：描述事实（「这周第三次临时加任务」）；
- E Express：表达感受与影响（「我的加班计划被打乱，比较焦虑」）；
- S Specify：提出具体请求（「下次请在周一前告知，好吗？」）；
- C Consequence：说明结果（对双方的影响，包括不满足时的自然结果）。
坚定而不攻击：音量平稳、不道歉式表达（「抱歉我可能不该说，但是……」删掉前缀）、重复立场（ broken record 技术：平静复读请求，不被带离主题）。
边界练习阶梯：从低风险拒绝开始（推销、顺手之劳）→中等（额外请求）→高（核心关系中的越界）；每次练习后记录「预想的灾难vs实际结果」——预期校正。

应用：被请求时先说「我看一下安排」给自己检查时间（讨好惯性需要延迟间隔）；区分「我想帮」与「我怕拒绝」；对方向你倾倒情绪时默问「这是谁的课题」——陪伴但不接管。', '# 自我边界与课题分离：谁的课题谁负责

阿德勒个体心理学核心实践「课题分离」：区分「这是谁的课题」——判断标准：某种选择带来的结果最终由谁承担、由谁面对。别人的评价是别人的课题；我的行动是我的课题。干涉别人的课题（强加期待、替人承担）与让别人干涉自己的课题（过度在意评价、把人生外包）都是人际摩擦之源。「分离课题不是人际关系的起点，而是终点」——先分清，再选择如何连接。
自我边界的心理功能：定义「我从哪里结束、别人从哪里开始」；边界清晰者才能给出真实承诺（「愿意」出于选择而非强迫）。
讨好模式（fawn，创伤反应第四种：战/逃/僵/讨好）：用取悦换取安全与被接纳；根源常为「冲突=危险」的早期经验；代价：真实需求长期不可见→ resentment 累积→突然断裂或慢性耗竭。
 Assertive（自信/坚定）训练——DESC脚本：
- D Describe：描述事实（「这周第三次临时加任务」）；
- E Express：表达感受与影响（「我的加班计划被打乱，比较焦虑」）；
- S Specify：提出具体请求（「下次请在周一前告知，好吗？」）；
- C Consequence：说明结果（对双方的影响，包括不满足时的自然结果）。
坚定而不攻击：音量平稳、不道歉式表达（「抱歉我可能不该说，但是……」删掉前缀）、重复立场（ broken record 技术：平静复读请求，不被带离主题）。
边界练习阶梯：从低风险拒绝开始（推销、顺手之劳）→中等（额外请求）→高（核心关系中的越界）；每次练习后记录「预想的灾难vs实际结果」——预期校正。

应用：被请求时先说「我看一下安排」给自己检查时间（讨好惯性需要延迟间隔）；区分「我想帮」与「我怕拒绝」；对方向你倾倒情绪时默问「这是谁的课题」——陪伴但不接管。
课题分离 阿德勒 自我边界 讨好型 讨好 assertive DESC 边界练习 separation of tasks', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_boundaries',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '课题分离', '阿德勒', '自我边界', '讨好型', '讨好', 'assertive', 'DESC', '边界练习']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '93778159-cfb9-5267-aa7c-36c6f600cb47', '135e382f-4a3c-55fe-8e15-8165f6784dac', '5b6ecd17-0f72-503a-969c-cbcb2fd08203', 'psych_philosophy', 1, '原理',
    NULL, NULL, 757, 911,
    '## 原理

原理：课题分离切断「他人评价=我的价值」的自动化链条，把评价权收回（内控点）；讨好的强化机制是负强化（冲突消失=安全），故需要「延迟-暴露-预期校正」的暴露练习打破；坚定表达降低对方的不确定性（明确规则减少试探），长期反而增加尊重——边界的博弈论：可预测的坚定比波动的善良建立更稳的合作均衡。', '## 原理

原理：课题分离切断「他人评价=我的价值」的自动化链条，把评价权收回（内控点）；讨好的强化机制是负强化（冲突消失=安全），故需要「延迟-暴露-预期校正」的暴露练习打破；坚定表达降低对方的不确定性（明确规则减少试探），长期反而增加尊重——边界的博弈论：可预测的坚定比波动的善良建立更稳的合作均衡。
课题分离 阿德勒 自我边界 讨好型 讨好 assertive DESC 边界练习 separation of tasks', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_boundaries',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '课题分离', '阿德勒', '自我边界', '讨好型', '讨好', 'assertive', 'DESC', '边界练习']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 价值观澄清与叙事身份：知道自己是谁
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    'bb1b2311-a0e9-5eec-802a-04a2fa1085de', 'psych_philosophy', 'REFERENCE', '价值观澄清与叙事身份：知道自己是谁', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    'de69c1de782b22cd20052de99bd73efffb275c5cb331798e1e01c9af101e4669', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_values',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["价值观", "价值观澄清", "ACT", "叙事身份", "McAdams", "自我距离", "第三人称", "人生故事", "values"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_values'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '75988599-98b7-5f53-9676-b2f0c824e872', 'bb1b2311-a0e9-5eec-802a-04a2fa1085de', 'psych_philosophy', '价值观澄清与叙事身份：知道自己是谁', 'psych_philosophy/self_values.md',
    'text/markdown', '.md', 'de69c1de782b22cd20052de99bd73efffb275c5cb331798e1e01c9af101e4669', decode('2320e4bbb7e580bce8a782e6be84e6b885e4b88ee58f99e4ba8be8baabe4bbbdefbc9ae79fa5e98193e887aae5b7b1e698afe8b0810a0ae4bbb7e580bce8a78220767320e79baee6a08720767320e585b4e8b6a3efbc9a0a2d20e4bbb7e580bce8a782efbc9de683b3e8a681e79a84e696b9e59091efbc88e3808ce68890e995bfe3808de3808ce8bf9ee68ea5e3808de3808ce8af9ae5ae9ee3808defbc89efbc8ce6b0b8e8bf9ce59ca8e98094e4b8ade697a0e6b395e3808ce5ae8ce68890e3808defbc9b0a2d20e79baee6a087efbc9de58fafe5ae8ce68890e79a84e9878ce7a88be7a291efbc9b0a2d20e585b4e8b6a3efbc9de5818fe5a5bde6b4bbe58aa8e38082e6b7b7e6b786e5afbce887b4e3808ce8bebee68890e79baee6a087e58db4e7a9bae8999ae3808defbc88e696b9e59091e99499e8808ce689a7e8a18ce58a9be5afb9efbc89e380820a41435420e4bbb7e580bce8a782e7bb83e4b9a0efbc88e68ea5e7bab3e689bfe8afbae79697e6b395efbc89efbc9a0a2d20e3808ce891ace7a4bce6b58be8af95e3808defbc9ae683b3e8b1a1e887aae5b7b1e79a84e891ace7a4bcefbc8ce5b88ce69c9be4bab2e58f8be5a682e4bd95e8af84e4bbb7e4bda0efbc9fe28094e28094e68fade7a4bae6b7b1e5b182e4bbb7e580bcefbc9b0a2d20e3808ce88d92e5b29be98089e68ba9e3808defbc9ae88ba5e58faae883bde4bf9de79599e4b889e7a78de4bbb7e580bcefbc8ce98089e593aae4b889e4b8aaefbc9f0a2d20e4bbb7e580bc7673e58aa8e69cbae79b98e782b9efbc9ae7bb99e7949fe6b4bbe9a286e59f9fefbc88e5b7a5e4bd9c2fe585b3e7b3bb2fe581a5e5bab72fe5ada6e4b9a0efbc89e59084e68993e58886efbc88312d3130efbc89efbc8ce3808ce9878de8a681e4bd86e4b88de9878de8a681e68a95e585a5e3808de79a84e890bde5b7aee58db3e4bbb7e580bc2de8a18ce58aa8e4b88de4b880e887b4e4bfa1e58fb7efbc9b0a2d20e4bbb7e580bce698afe7bd97e79b98e4b88de698afe79baee79a84e59cb0efbc9ae3808ce68890e4b8bae8af9ae5ae9ee79a84e4babae3808de58fafe68c81e7bbade8b7b5e8a18cefbc8ce3808ce8bf99e6aca1e88083e8af95e7acace4b880e3808de58fafe5ae8ce68890e28094e28094e5898de88085e68f90e4be9be697a0e99990e6848fe4b989e69da5e6ba90e380820ae58f99e4ba8be8baabe4bbbdefbc8844616e204d634164616d73efbc89efbc9ae4babae6a0bce79a84e58fa6e4b880e99da2e698afe3808ce68891e8aeb2e7bb99e887aae5b7b1e79a84e69585e4ba8be3808de28094e28094e8baabe4bbbde794b1e887aae4bca0e5bc8fe58f99e4ba8be69e84e980a0efbc9b0a2d20e6a0b8e5bf83e69585e4ba8befbc88726564656d7074696f6e2073657175656e636520e69591e8b58ee5ba8fe58897efbc9ae59d8fe4ba8be28692e5a5bde4ba8be79a84e58f99e4ba8be8bdace58c96efbc89e4b88ee6b1a1e69f93e5ba8fe58897efbc88e5a5bde4ba8be28692e59d8fe4ba8befbc89e9a284e6b58be5bf83e790862077656c6c6265696e6720e5b7aee5bc82efbc9b0a2d20e7949fe6b4bbe4b8bbe9a298efbc886167656e637920e4b8bbe5afbc767320636f6d6d756e696f6e20e4b8bbe5afbcefbc89e38081e58aa8e69cbae38081e79baee6a087e59ca8e58f99e4ba8be4b8ade695b4e59088efbc9b0a2d20e9878de58699e7bb83e4b9a0efbc9ae68a8ae3808ce68891e698afe4b880e4b8aae5a4b1e8b4a5e88085e3808de9878de58699e4b8bae585b7e4bd93e4ba8be4bbb6e58f99e4ba8befbc88e3808ce68891e59ca858e9a1b9e79baee4b8ade5a4b1e8b4a5e4ba86efbc8ce68891e5ada6e588b0e4ba8659e3808defbc89e28094e28094e68a8ae8baabe4bbbde588a4e696ade8bf98e58e9fe4b8bae4ba8be4bbb6e68f8fe8bfb0efbc88e4b88ee58f99e4ba8be79697e6b395e3808ce5a496e58c96e3808de68a80e69cafe5908ce6ba90efbc9a5768697465202620457073746f6ee28094e28094e4babae4b88de698afe997aee9a298efbc8ce997aee9a298e6898de698afe997aee9a298efbc89e380820ae887aae68891e8b79de7a6bbefbc8873656c662d64697374616e63696e67efbc8c457468616e204b726f7373efbc89efbc9a0a2d20e794a8e7acace4b889e4babae7a7b02fe887aae5b7b1e79a84e5908de5ad97e5afb9e887aae5b7b1e8afb4e8af9defbc88e3808ce6b288e5bf83e6b2abefbc8ce4bda0e78eb0e59ca8e6849fe588b0e280a6e280a6e4b8bae4bb80e4b988efbc9fe3808defbc89e28094e28094e9998de4bd8ee68385e7bbaae58f8de5ba94e38081e68f90e58d87e699bae685a7e68ea8e79086efbc8820666c79206f6e207468652077616c6c20e8a786e8a792efbc89efbc9b0a2d20e3808ce4b8bae4bb80e4b988e3808d7673e3808ce698afe4bb80e4b988e3808defbc9ae997aee3808ce4b8bae4bb80e4b988e68891e4bc9ae8bf99e6a0b7e3808defbc88e58f8de5888de999b7e998b1efbc897673e3808ce4b8bae4bb80e4b988e4bc9ae58f91e7949fe8bf99e7a78de4ba8be3808defbc88e58886e69e90e5afbce59091efbc89e28094e28094e7a094e7a9b6efbc9ae3808ce4b8bae4bb80e4b9882be68891e3808de58fa5e5bc8fe8afb1e58f91e58f8de5888defbc8ce694b9e58699e4b8bae585b7e4bd93e59ba0e69e9ce58886e69e90e380820a0ae5ba94e794a8efbc9ae6af8fe5b9b4e4b880e6aca1e4bbb7e580bce8a782e79b98e782b9efbc88e9a286e59f9fe68993e588862be68e92e5ba8fefbc89efbc9be586b3e7ad96e586b2e7aa81e697b6e997aee3808ce593aae4b8aae98089e68ba9e7aca6e59088e68891e79a84e593aae4b8aae4bbb7e580bce3808defbc9be887aae68891e689b9e8af84e697b6e794a8e7acace4b889e4babae7a7b0e694b9e58699efbc88e5908de5ad972be5bd93e4b88be78ab6e680812be4b880e4b8aae5bbbae8aebee680a7e8a18ce58aa8efbc89efbc9be68a8ae3808ce68891e698afe280a6e280a6e79a84e4babae3808de8baabe4bbbde58fa5e694b9e58699e4b8bae3808ce68891e59ca8e280a6e280a6e4ba8be4b88ae5819ae588b0e4ba862fe6b2a1e5819ae588b0e3808de380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae4bbb7e580bce8a782e68f90e4be9be8b685e8b68ae585b7e4bd93e79baee6a087e79a84e6848fe4b989e8bf9ee7bbade680a7efbc88e696b9e59091e6849fefbc89efbc8ce79baee6a087e8bebee68890e5908ee79a84e7a9bae8999ae6ba90e4ba8ee4bbb7e580bc2de8a18ce58aa8e696ade8a382efbc9be58f99e4ba8be8baabe4bbbde79086e8aebaefbc9ae4babae698afe3808ce8aeb2e69585e4ba8be79a84e58aa8e789a9e3808defbc8ce8baabe4bbbde698afe58f99e4ba8be79a84e4baa7e789a9e28692e58f99e4ba8be58fafe9878de69e84efbc88e8aeb0e5bf86e4b88de698afe5ad98e6a1a3e8808ce698afe7bc96e8be91efbc89efbc9be887aae68891e8b79de7a6bbe9809ae8bf87e8a786e8a792e58887e68da2e6bf80e6b4bbe58886e69e90e6a8a1e5bc8fefbc88e5bf83e79086e8b79de7a6bbe28692e585b7e4bd93e6b0b4e5b9b3e8a7a3e9878ae79086e8aebaefbc8ce8a7a3e9878ae6b0b4e5b9b3e79086e8aebaefbc89efbc8ce68a8ae68385e7bbaae4ba8be4bbb6e8bdace4b8bae58fafe58886e69e90e997aee9a298e380820a', 'hex'),
    2718, 1044,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_values'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '0f3ad8fd-7dd9-5973-b6f8-0e367765799a', '75988599-98b7-5f53-9676-b2f0c824e872', 'bb1b2311-a0e9-5eec-802a-04a2fa1085de', 'psych_philosophy', 0, '自我认知·价值观澄清与叙事身份：知道自己是谁',
    NULL, NULL, 0, 893,
    '# 价值观澄清与叙事身份：知道自己是谁

价值观 vs 目标 vs 兴趣：
- 价值观＝想要的方向（「成长」「连接」「诚实」），永远在途中无法「完成」；
- 目标＝可完成的里程碑；
- 兴趣＝偏好活动。混淆导致「达成目标却空虚」（方向错而执行力对）。
ACT 价值观练习（接纳承诺疗法）：
- 「葬礼测试」：想象自己的葬礼，希望亲友如何评价你？——揭示深层价值；
- 「荒岛选择」：若只能保留三种价值，选哪三个？
- 价值vs动机盘点：给生活领域（工作/关系/健康/学习）各打分（1-10），「重要但不重要投入」的落差即价值-行动不一致信号；
- 价值是罗盘不是目的地：「成为诚实的人」可持续践行，「这次考试第一」可完成——前者提供无限意义来源。
叙事身份（Dan McAdams）：人格的另一面是「我讲给自己的故事」——身份由自传式叙事构造；
- 核心故事（redemption sequence 救赎序列：坏事→好事的叙事转化）与污染序列（好事→坏事）预测心理 wellbeing 差异；
- 生活主题（agency 主导vs communion 主导）、动机、目标在叙事中整合；
- 重写练习：把「我是一个失败者」重写为具体事件叙事（「我在X项目中失败了，我学到了Y」）——把身份判断还原为事件描述（与叙事疗法「外化」技术同源：White & Epston——人不是问题，问题才是问题）。
自我距离（self-distancing，Ethan Kross）：
- 用第三人称/自己的名字对自己说话（「沈心沫，你现在感到……为什么？」）——降低情绪反应、提升智慧推理（ fly on the wall 视角）；
- 「为什么」vs「是什么」：问「为什么我会这样」（反刍陷阱）vs「为什么会发生这种事」（分析导向）——研究：「为什么+我」句式诱发反刍，改写为具体因果分析。

应用：每年一次价值观盘点（领域打分+排序）；决策冲突时问「哪个选择符合我的哪个价值」；自我批评时用第三人称改写（名字+当下状态+一个建设性行动）；把「我是……的人」身份句改写为「我在……事上做到了/没做到」。', '# 价值观澄清与叙事身份：知道自己是谁

价值观 vs 目标 vs 兴趣：
- 价值观＝想要的方向（「成长」「连接」「诚实」），永远在途中无法「完成」；
- 目标＝可完成的里程碑；
- 兴趣＝偏好活动。混淆导致「达成目标却空虚」（方向错而执行力对）。
ACT 价值观练习（接纳承诺疗法）：
- 「葬礼测试」：想象自己的葬礼，希望亲友如何评价你？——揭示深层价值；
- 「荒岛选择」：若只能保留三种价值，选哪三个？
- 价值vs动机盘点：给生活领域（工作/关系/健康/学习）各打分（1-10），「重要但不重要投入」的落差即价值-行动不一致信号；
- 价值是罗盘不是目的地：「成为诚实的人」可持续践行，「这次考试第一」可完成——前者提供无限意义来源。
叙事身份（Dan McAdams）：人格的另一面是「我讲给自己的故事」——身份由自传式叙事构造；
- 核心故事（redemption sequence 救赎序列：坏事→好事的叙事转化）与污染序列（好事→坏事）预测心理 wellbeing 差异；
- 生活主题（agency 主导vs communion 主导）、动机、目标在叙事中整合；
- 重写练习：把「我是一个失败者」重写为具体事件叙事（「我在X项目中失败了，我学到了Y」）——把身份判断还原为事件描述（与叙事疗法「外化」技术同源：White & Epston——人不是问题，问题才是问题）。
自我距离（self-distancing，Ethan Kross）：
- 用第三人称/自己的名字对自己说话（「沈心沫，你现在感到……为什么？」）——降低情绪反应、提升智慧推理（ fly on the wall 视角）；
- 「为什么」vs「是什么」：问「为什么我会这样」（反刍陷阱）vs「为什么会发生这种事」（分析导向）——研究：「为什么+我」句式诱发反刍，改写为具体因果分析。

应用：每年一次价值观盘点（领域打分+排序）；决策冲突时问「哪个选择符合我的哪个价值」；自我批评时用第三人称改写（名字+当下状态+一个建设性行动）；把「我是……的人」身份句改写为「我在……事上做到了/没做到」。
价值观 价值观澄清 ACT 叙事身份 McAdams 自我距离 第三人称 人生故事 values', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_values',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '价值观', '价值观澄清', 'ACT', '叙事身份', 'McAdams', '自我距离', '第三人称', '人生故事']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '780d563b-122b-59ae-99ac-849716eabc81', '75988599-98b7-5f53-9676-b2f0c824e872', 'bb1b2311-a0e9-5eec-802a-04a2fa1085de', 'psych_philosophy', 1, '原理',
    NULL, NULL, 895, 1044,
    '## 原理

原理：价值观提供超越具体目标的意义连续性（方向感），目标达成后的空虚源于价值-行动断裂；叙事身份理论：人是「讲故事的动物」，身份是叙事的产物→叙事可重构（记忆不是存档而是编辑）；自我距离通过视角切换激活分析模式（心理距离→具体水平解释理论，解释水平理论），把情绪事件转为可分析问题。', '## 原理

原理：价值观提供超越具体目标的意义连续性（方向感），目标达成后的空虚源于价值-行动断裂；叙事身份理论：人是「讲故事的动物」，身份是叙事的产物→叙事可重构（记忆不是存档而是编辑）；自我距离通过视角切换激活分析模式（心理距离→具体水平解释理论，解释水平理论），把情绪事件转为可分析问题。
价值观 价值观澄清 ACT 叙事身份 McAdams 自我距离 第三人称 人生故事 values', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_values',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '价值观', '价值观澄清', 'ACT', '叙事身份', 'McAdams', '自我距离', '第三人称', '人生故事']::text[]
) ON CONFLICT (id) DO NOTHING;

-- 自我认知 · 自我关怀：像对待好朋友一样对待自己
INSERT INTO knowledge_source_registry(
    id, domain, source_type, title, publisher, canonical_uri,
    language_code, reliability, applicability, checksum, source_ref,
    verification, visibility, partition, mutability, metadata, idempotency_key
) VALUES (
    '9e87a1af-b557-57b8-b616-bd274fa3cc7b', 'psych_philosophy', 'REFERENCE', '自我关怀：像对待好朋友一样对待自己', 'amo-local-knowledge', NULL,
    'zh', 'EDITORIAL', '{"category": "self_awareness", "category_label": "自我认知"}'::jsonb,
    '0eca63f3f1ee0bbac10de7200a6f7233537fdf421b116065ac44409badec4d93', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_compassion',
    'UNCONFIRMED', 'PUBLIC', 'GROWTH', 'APPEND_ONLY',
    '{"category": "self_awareness", "category_label": "自我认知", "keywords": ["自我关怀", "self-compassion", "Neff", "自我批评", "共同人性", "自我价值感", "自我关怀vs自尊"], "seed_file": "seed/psych_philosophy/psych_philosophy_corpus.json", "local_only": true}'::jsonb,
    'psych-philosophy::self_compassion'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_documents(
    id, source_id, domain, title, file_name, media_type, file_extension,
    content_sha256, original_bytes, original_size_bytes, extracted_characters,
    parser_name, parser_version, language_code, visibility, partition, source_ref
) VALUES (
    '20270667-f10e-53cd-b61b-ab3da071e919', '9e87a1af-b557-57b8-b616-bd274fa3cc7b', 'psych_philosophy', '自我关怀：像对待好朋友一样对待自己', 'psych_philosophy/self_compassion.md',
    'text/markdown', '.md', '0eca63f3f1ee0bbac10de7200a6f7233537fdf421b116065ac44409badec4d93', decode('2320e887aae68891e585b3e68080efbc9ae5838fe5afb9e5be85e5a5bde69c8be58f8be4b880e6a0b7e5afb9e5be85e887aae5b7b10a0a4b72697374696e204e65666620e887aae68891e585b3e68080e4b889e68890e58886efbc88e4b88ee887aae68891e689b9e8af84e6ada3e4baa4efbc8ce99d9ee585b6e58f8de99da2efbc89efbc9a0a312e20e59684e5be85e887aae5b7b1efbc8873656c662d6b696e646e657373efbc89efbc9ae5a4b1e8b4a5e697b6e4bba5e79086e8a7a3e4b88ee6b8a9e69a96e59b9ee5ba94e887aae5b7b1efbc8ce8808ce99d9ee4b8a5e58e89e5aea1e588a4efbc9b0a322e20e585b1e5908ce4babae680a7efbc88636f6d6d6f6e2068756d616e697479efbc89efbc9ae5a4b1e8b4a5e4b88ee4b88de8b6b3e698afe4babae7b1bbe585b1e5908ce7bb8fe9aa8ce28094e28094e3808ce68891e59ca8e58f97e88ba6efbc8ce8bf99e4b88de698afe68891e4b880e4b8aae4babae79a84e5ada4e7ab8be5a4b1e8b4a5e3808defbc9b0a332e20e6ada3e5bfb5efbc886d696e6466756c6e657373efbc89efbc9ae4bba5e5b9b3e8a1a1e5bf83e8a789e5af9fe7979be88ba6efbc8ce697a2e4b88de58e8be68a91e4b99fe4b88de5a4b8e5a4a7efbc88e3808ce8bf99e79c9fe79a84e5be88e99abee3808defbc8be3808ce68891e6ada4e588bbe69c89e8bf99e7a78de6849fe58f97e3808defbc89e380820ae887aae68891e585b3e6808020767320e887aae5b08aefbc88e585b3e994aee58cbae58886efbc89efbc9a0a2d20e887aae5b08aefbc9de8af84e4bcb0e680a7efbc88e68891e6af94e5b9b3e59d87e6b0b4e5b9b3e5a5bde59097efbc9fe4be9de8b596e6af94e8be83e4b88ee68890e8b4a5e6b3a2e58aa8efbc89efbc9b0a2d20e887aae68891e585b3e68080efbc9de697a0e69da1e4bbb6e79a84efbc88e697a0e8aebae8a1a8e78eb0e5a682e4bd95efbc8ce68891e983bde580bce5be97e59684e5be85e887aae5b7b1efbc89efbc9b0a2d20e887aae5b08ae59ca8e5a4b1e8b4a5e697b6e5b4a9e5a18cefbc88e6af94e8be83e58aa3e58abfefbc89efbc8ce887aae68891e585b3e68080e59ca8e5a4b1e8b4a5e697b6e590afe58aa8efbc88e99c80e8a681e697b6e59ca8e59cbaefbc89efbc9be9ab98e887aae5b08ae88085e8b4ace4bd8ee4bb96e4babae697b6e6898de7a8b3e5ae9aefbc8ce887aae68891e585b3e68080e4b88de4be9de8b596e4bc98e4ba8ee4bb96e4babae380820ae5ae9ee8af81e69588e5ba94efbc884e65666620e58f8ae5908ee7bbade58583e58886e69e90efbc89efbc9a0a2d20e887aae68891e585b3e68080e4b88ee68a91e98381e38081e784a6e89991e38081e58e8be58a9be8b49fe79bb8e585b3efbc8ce4b88ee7949fe6b4bbe6bba1e6848fe5baa6e6ada3e79bb8e585b3efbc9b0a2d20e887aae68891e585b3e68080e4b88de9998de4bd8ee8bf9be58f96e5bf83e28094e28094e58f8de79bb4e8a789e58f91e78eb0efbc9ae5aeb3e68095e5a4b1e8b4a5e79a84e4babae887aae68891e689b9e8af84e9a9b1e58aa8efbc8ce4bd86e887aae68891e585b3e68080e88085e4bb8ee5a4b1e8b4a5e4b8ade681a2e5a48de69bb4e5bfabe38081e69bb4e684bfe6848fe5868de6aca1e5b09de8af95efbc88e887aae68891e689b9e8af84e8a7a6e58f91e5a881e88381e58f8de5ba94e28692e59b9ee981bfefbc9be887aae68891e585b3e68080e68f90e4be9be5ae89e585a8e59fbae59cb0e28692e99da2e5afb9efbc89efbc9b0a2d20e3808ce887aae68891e689b9e8af84e698afe59d8fe88081e5b888e3808defbc9ae68190e683a7e9a9b1e58aa8e694b9e58f98e28692e998b2e5bea1e4b88ee99a90e8978fe99499e8afafefbc9be59684e6848fe9a9b1e58aa8e694b9e58f98e28692e689bfe8aea4e4b88ee4bfaee6ada3e380820ae887aae68891e689b9e8af84e79a842066756e6374696f6e20e4b88ee69bbfe68da2efbc9a0a2d20e887aae68891e689b9e8af84e79a84e8bf9be58c96e58a9fe883bdefbc88e7a4bee4bc9ae8a784e588b6e6a8a1e68b9fefbc89efbc9ae6a8a1e68b9fe4bb96e4babae6b3a8e8a786e4bba5e4bf83e8bf9be8a18ce4b8bae8b083e695b4e28094e28094e4bd86e8bf87e5baa6e6bf80e6b4bbe697b6e5a881e88381e7b3bbe7bb9fe58e8be58092e5ada6e4b9a0e7b3bbe7bb9fefbc9b0a2d20e69bbfe68da2e7bb83e4b9a0efbc9ae3808ce5a682e69e9ce69c80e5a5bde79a84e69c8be58f8be8afb4e4ba86e8bf99e58fa5e8af9defbc8ce68891e4bc9ae6808ee4b988e59b9ee5ba94efbc9fe3808de28692e68a8ae982a3e6aeb5e8af9de5afb9e887aae5b7b1e8afb4efbc9b0a2d20e887aae68891e585b3e68080e4bc91e681afefbc8873656c662d636f6d70617373696f6e20627265616befbc89efbc9ae3808ce8bf99e4b88de9a1baefbc88e6ada3e5bfb5efbc89e2869220e58f97e88ba6e698afe4babae7b1bbe585b1e5908ce7bb8fe9aa8cefbc88e585b1e5908ce4babae680a7efbc89e2869220e684bfe68891e59684e5be85e887aae5b7b1efbc88e59684e5be85efbc89e3808de4b889e58fa5e9bb98e5bfb5efbc9b0a2d20e68588e682b2e784a6e782b9e79697e6b395efbc8847696c62657274efbc89efbc9ae794a8e5ae89e68a9a2de4bf9de68aa4e7b3bbe7bb9fe6848fe8b1a1e69bbfe4bba3e5a881e88381e7b3bbe7bb9fefbc88e6bc94e58c96e58f96e59091efbc9ae593bae4b9b3e7b1bbe785a7e9a1bee5908ee4bba3e79a84e7b3bbe7bb9fe58fafe8a2abe683b3e8b1a1e6bf80e6b4bbefbc89e380820a0ae5ba94e794a8efbc9ae5a4b1e8b4a5e697a5e8aeb0e694b9e58699e28094e28094e68a8ae887aae68891e694bbe587bbe6aeb5e890bde9878de58699e4b8bae3808ce69c8be58f8be4bc9ae6808ee4b988e8afb4e3808defbc9be887aae68891e585b3e68080e4bc91e681afe4b889e58fa5e5bc8fefbc9be58cbae58886e3808ce68891e99c80e8a681e694b9e8bf9be3808de4b88ee3808ce68891e99c80e8a681e59684e5be85e3808de28094e28094e4b8a4e88085e5b8b8e5908ce697b6e4b8bae79c9fefbc8ce58588e59684e5be85e5908ee694b9e8bf9befbc88e5ae89e585a8e59fbae59cb0e69588e5ba94efbc89e380820a0a232320e58e9fe790860a0ae58e9fe79086efbc9ae887aae68891e689b9e8af84e6bf80e6b4bbe5a881e88381e58f8de5ba94e7b3bbe7bb9fefbc88e79aaee8b4a8e98687e38081e59b9ee981bfe38081e99a90e8978fefbc89efbc8ce887aae68891e585b3e68080e6bf80e6b4bbe5ae89e68a9ae7b3bbe7bb9fefbc88e582ace4baa7e7b4a0e38081e5ae89e585a8e59fbae59cb0efbc89efbc8ce5908ee88085e4bf9de79599e8aea4e79fa5e5b8a6e5aebde794a8e4ba8ee5ae9ee99985e4bfaee6ada3efbc9be585b1e5908ce4babae680a7e58887e696ade3808ce5ada4e7ab8be5a4b1e8b4a5e3808de79a84e7be9ee880bbe5beaae78eafefbc88e7be9ee880bb3de99a90e8978fe586b2e58aa8e28692e7a4bee4bc9ae8bf9ee68ea5e696ade8a382e28692e681b6e58c96efbc89efbc9be697a0e69da1e4bbb6e680a7e4bdbfe887aae68891e4bbb7e580bce4b88ee8a1a8e78eb0e884b1e992a9efbc8ce58692e999a9e4b88ee78aafe99499e4b88de5868de5a881e88381e887aae68891e5ad98e7bbade28094e28094e68890e995bfe68980e99c80e5bf83e79086e5ae89e585a8e79a84e69da5e6ba90e380820a', 'hex'),
    2733, 1019,
    'psych_philosophy_seed', '1.0', 'zh', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_compassion'
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    'b6a6c0ab-cf10-59d0-aa60-b259ff6c61f6', '20270667-f10e-53cd-b61b-ab3da071e919', '9e87a1af-b557-57b8-b616-bd274fa3cc7b', 'psych_philosophy', 0, '自我认知·自我关怀：像对待好朋友一样对待自己',
    NULL, NULL, 0, 867,
    '# 自我关怀：像对待好朋友一样对待自己

Kristin Neff 自我关怀三成分（与自我批评正交，非其反面）：
1. 善待自己（self-kindness）：失败时以理解与温暖回应自己，而非严厉审判；
2. 共同人性（common humanity）：失败与不足是人类共同经验——「我在受苦，这不是我一个人的孤立失败」；
3. 正念（mindfulness）：以平衡心觉察痛苦，既不压抑也不夸大（「这真的很难」＋「我此刻有这种感受」）。
自我关怀 vs 自尊（关键区分）：
- 自尊＝评估性（我比平均水平好吗？依赖比较与成败波动）；
- 自我关怀＝无条件的（无论表现如何，我都值得善待自己）；
- 自尊在失败时崩塌（比较劣势），自我关怀在失败时启动（需要时在场）；高自尊者贬低他人时才稳定，自我关怀不依赖优于他人。
实证效应（Neff 及后续元分析）：
- 自我关怀与抑郁、焦虑、压力负相关，与生活满意度正相关；
- 自我关怀不降低进取心——反直觉发现：害怕失败的人自我批评驱动，但自我关怀者从失败中恢复更快、更愿意再次尝试（自我批评触发威胁反应→回避；自我关怀提供安全基地→面对）；
- 「自我批评是坏老师」：恐惧驱动改变→防御与隐藏错误；善意驱动改变→承认与修正。
自我批评的 function 与替换：
- 自我批评的进化功能（社会规制模拟）：模拟他人注视以促进行为调整——但过度激活时威胁系统压倒学习系统；
- 替换练习：「如果最好的朋友说了这句话，我会怎么回应？」→把那段话对自己说；
- 自我关怀休息（self-compassion break）：「这不顺（正念）→ 受苦是人类共同经验（共同人性）→ 愿我善待自己（善待）」三句默念；
- 慈悲焦点疗法（Gilbert）：用安抚-保护系统意象替代威胁系统（演化取向：哺乳类照顾后代的系统可被想象激活）。

应用：失败日记改写——把自我攻击段落重写为「朋友会怎么说」；自我关怀休息三句式；区分「我需要改进」与「我需要善待」——两者常同时为真，先善待后改进（安全基地效应）。', '# 自我关怀：像对待好朋友一样对待自己

Kristin Neff 自我关怀三成分（与自我批评正交，非其反面）：
1. 善待自己（self-kindness）：失败时以理解与温暖回应自己，而非严厉审判；
2. 共同人性（common humanity）：失败与不足是人类共同经验——「我在受苦，这不是我一个人的孤立失败」；
3. 正念（mindfulness）：以平衡心觉察痛苦，既不压抑也不夸大（「这真的很难」＋「我此刻有这种感受」）。
自我关怀 vs 自尊（关键区分）：
- 自尊＝评估性（我比平均水平好吗？依赖比较与成败波动）；
- 自我关怀＝无条件的（无论表现如何，我都值得善待自己）；
- 自尊在失败时崩塌（比较劣势），自我关怀在失败时启动（需要时在场）；高自尊者贬低他人时才稳定，自我关怀不依赖优于他人。
实证效应（Neff 及后续元分析）：
- 自我关怀与抑郁、焦虑、压力负相关，与生活满意度正相关；
- 自我关怀不降低进取心——反直觉发现：害怕失败的人自我批评驱动，但自我关怀者从失败中恢复更快、更愿意再次尝试（自我批评触发威胁反应→回避；自我关怀提供安全基地→面对）；
- 「自我批评是坏老师」：恐惧驱动改变→防御与隐藏错误；善意驱动改变→承认与修正。
自我批评的 function 与替换：
- 自我批评的进化功能（社会规制模拟）：模拟他人注视以促进行为调整——但过度激活时威胁系统压倒学习系统；
- 替换练习：「如果最好的朋友说了这句话，我会怎么回应？」→把那段话对自己说；
- 自我关怀休息（self-compassion break）：「这不顺（正念）→ 受苦是人类共同经验（共同人性）→ 愿我善待自己（善待）」三句默念；
- 慈悲焦点疗法（Gilbert）：用安抚-保护系统意象替代威胁系统（演化取向：哺乳类照顾后代的系统可被想象激活）。

应用：失败日记改写——把自我攻击段落重写为「朋友会怎么说」；自我关怀休息三句式；区分「我需要改进」与「我需要善待」——两者常同时为真，先善待后改进（安全基地效应）。
自我关怀 self-compassion Neff 自我批评 共同人性 自我价值感 自我关怀vs自尊', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_compassion',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '自我关怀', 'self-compassion', 'Neff', '自我批评', '共同人性', '自我价值感', '自我关怀vs自尊']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_document_chunks(
    id, document_id, source_id, domain, chunk_index, section_title,
    page_start, page_end, character_start, character_end,
    content, search_text, visibility, partition, source_ref,
    reality_mode, freshness, tags
) VALUES (
    '15a8a376-512c-5668-991c-ee9ed43f9ca4', '20270667-f10e-53cd-b61b-ab3da071e919', '9e87a1af-b557-57b8-b616-bd274fa3cc7b', 'psych_philosophy', 1, '原理',
    NULL, NULL, 869, 1019,
    '## 原理

原理：自我批评激活威胁反应系统（皮质醇、回避、隐藏），自我关怀激活安抚系统（催产素、安全基地），后者保留认知带宽用于实际修正；共同人性切断「孤立失败」的羞耻循环（羞耻=隐藏冲动→社会连接断裂→恶化）；无条件性使自我价值与表现脱钩，冒险与犯错不再威胁自我存续——成长所需心理安全的来源。', '## 原理

原理：自我批评激活威胁反应系统（皮质醇、回避、隐藏），自我关怀激活安抚系统（催产素、安全基地），后者保留认知带宽用于实际修正；共同人性切断「孤立失败」的羞耻循环（羞耻=隐藏冲动→社会连接断裂→恶化）；无条件性使自我价值与表现脱钩，冒险与犯错不再威胁自我存续——成长所需心理安全的来源。
自我关怀 self-compassion Neff 自我批评 共同人性 自我价值感 自我关怀vs自尊', 'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#self_compassion',
    'REAL_WORLD_SOURCE', 'CURRENT', ARRAY['category:self_awareness', 'category_label:自我认知', '自我关怀', 'self-compassion', 'Neff', '自我批评', '共同人性', '自我价值感', '自我关怀vs自尊']::text[]
) ON CONFLICT (id) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '217f270f-93b3-564a-83fe-b2c005dbc156', 'psych_philosophy', '认知偏差', 'cognitive bias', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '4599447a-e690-5ded-919e-22358ae70122', 'psych_philosophy', '锚定效应', 'anchoring', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '5e6e5f39-7257-56df-a2a1-8a0b3528e788', 'psych_philosophy', '认知重评', 'cognitive reappraisal', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '1e69ccc9-3909-55c2-b529-83955c3eb2b7', 'psych_philosophy', '情绪调节', 'emotion regulation', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '7bbdf657-d121-555a-aebe-1d568c0bc625', 'psych_philosophy', '依恋', 'attachment', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '3bf82fb2-a769-5cff-a168-5293f280fe1e', 'psych_philosophy', '焦虑型依恋', 'anxious attachment', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '8a6a5fc2-51bb-576a-9631-1e0bcd38c098', 'psych_philosophy', '回避型依恋', 'avoidant attachment', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'cb6038b2-9541-597f-b50e-8ebbfc48ba44', 'psych_philosophy', '追逃循环', 'pursuit withdrawal', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'cd3c1b26-8c41-52a4-8961-5a8891d0e78e', 'psych_philosophy', '非暴力沟通', 'NVC', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'bd9d6097-341e-5dda-a3cf-a9ac00f5788d', 'psych_philosophy', '爱的语言', 'love languages', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'f8018fb0-38a0-5e99-b674-2e9638c6f482', 'psych_philosophy', '成长型思维', 'growth mindset', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '321b335b-c92f-581f-8692-088fb8b8a351', 'psych_philosophy', '固定型思维', 'fixed mindset', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '709b19f2-ad32-52a0-93b6-2edb2d1dea05', 'psych_philosophy', '心流', 'flow', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'bfe3c439-b075-5daa-a374-f8fba49e4cef', 'psych_philosophy', '课题分离', 'separation of tasks', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'b8cb47e3-55c4-5676-b77a-1c80cdcc135c', 'psych_philosophy', '认知失调', 'cognitive dissonance', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'bf5f0855-847b-5824-b602-7509a1268d5e', 'psych_philosophy', '存在主义', 'existentialism', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '4df896cb-beb2-5dab-8960-2bc6682f4c80', 'psych_philosophy', '斯多葛', 'stoicism', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '367112c7-56ed-5adc-8c90-c0202fe88a94', 'psych_philosophy', '大五人格', 'Big Five', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '94c6526f-d95b-57a5-b096-bb990b5dc4e9', 'psych_philosophy', '苏格拉底', 'Socrates', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'ae21a87d-d596-581d-920d-a2054991ed8a', 'psych_philosophy', '孔子', 'Confucius', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '5b30b7a4-b064-5a24-8f3d-05e9e60bfadc', 'psych_philosophy', '道家', 'Daoism', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '40e5117e-daab-5632-b180-1fa103d9827b', 'psych_philosophy', '戈特曼', 'Gottman', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    '14227d35-a9b4-5fad-87ca-00aeaccf4c96', 'psych_philosophy', '自我关怀', 'self-compassion', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'de122daf-a432-5d6d-94db-4eb2bf905713', 'psych_philosophy', 'BATNA', '最佳替代方案', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'a6bf3f7e-5d17-5a8f-acc7-85e606ff75c8', 'psych_philosophy', '四骑士', 'four horsemen', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;

INSERT INTO knowledge_local_terms(
    id, domain, canonical_term, alias_term, language_code, weight,
    visibility, partition, source_ref
) VALUES (
    'e54f93bb-98fe-510b-b845-e8b0155964fc', 'psych_philosophy', '自我分化', 'differentiation', 'zh', 0.9,
    'PUBLIC', 'GROWTH', 'seed/psych_philosophy/psych_philosophy_corpus.json#local_terms'
) ON CONFLICT (domain, canonical_term, alias_term, visibility) DO NOTHING;
COMMIT;
