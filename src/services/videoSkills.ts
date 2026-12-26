/** Built-in production skills are creative instructions, not downloaded executable plugins. */
export const VIDEO_SKILLS = [
    {id:'general', title:'Đa chủ đề', summary:'Bất kỳ ý tưởng gốc nào; mở đầu, diễn biến, kết thúc rõ.',
        planning:'Chuyển ý tưởng thành câu chuyện hoặc trình tự dễ hiểu; mỗi cảnh có mục đích rõ ràng. Không tự thêm chi tiết mâu thuẫn với yêu cầu.',
        visual:'Use clear framing and purposeful camera motion. Maintain visual continuity between adjacent shots.', keywords:[]},
    {id:'romance', title:'Phim tình cảm / kịch ngắn', summary:'Nhân vật nhất quán, diễn xuất tự nhiên, cảm xúc tăng dần.',
        planning:'Tạo nhịp gặp gỡ hoặc xung đột, phát triển cảm xúc và kết thúc có ý nghĩa. Giữ cố định danh tính, quan hệ và ngôi xưng; mô tả người nói và người nghe khi kịch bản có lời thoại.',
        visual:'Prioritize natural acting, eye lines, motivated shot/reverse-shot framing and subtle emotional close-ups. Avoid unexplained wardrobe or identity changes.', keywords:['tình yêu','tình cảm','chuyện tình','đinh và ninh','lãng mạn','kịch ngắn']},
    {id:'music-video', title:'MV ca nhạc', summary:'Hình ảnh theo cấu trúc bài hát và tiết tấu được cung cấp.',
        planning:'Nếu người dùng có mốc nhạc, chia hình ảnh theo intro, lời, điệp khúc và outro tương ứng. Chỉ dùng nhạc do người dùng cung cấp có quyền sử dụng hoặc nhạc nguyên bản; không giả định lời hát, nhịp hoặc khẩu hình chưa được kiểm chứng.',
        visual:'Plan performance and narrative cutaways with timing markers if supplied. No generated singing or automatic lip-sync claim; keep performers visually consistent.', keywords:['mv ca nhạc','video ca nhạc','music video','mv','lời bài hát']},
    {id:'social', title:'TikTok / Reels / Shorts', summary:'Mở đầu thu hút, hành động dễ nhìn trên điện thoại.',
        planning:'Đặt nội dung quan trọng ở cảnh đầu, triển khai một ý chính, kết thúc ngắn gọn. Không dùng tiêu đề gây hiểu nhầm, cam kết giả hoặc câu kéo sai sự thật.',
        visual:'Compose for mobile viewing, use clear silhouettes and brisk purposeful cuts. Keep the central action within safe framing for later captions.', keywords:['tiktok','reels','shorts','video ngắn mạng xã hội']},
    {id:'product', title:'Quảng cáo / giới thiệu sản phẩm', summary:'Cận cảnh sản phẩm, minh họa lợi ích có căn cứ.',
        planning:'Mở đầu bằng nhu cầu, giới thiệu sản phẩm, minh họa công dụng được cung cấp và kết thúc với hành động phù hợp. Không tự bịa giá, chứng nhận, công dụng hay đánh giá khách hàng.',
        visual:'Preserve actual product shape, packaging and supplied brand references. Use readable product details, controlled light and realistic demonstrations.', keywords:['quảng cáo','sản phẩm','bán hàng','giới thiệu dịch vụ']},
    {id:'education', title:'Giáo dục / hướng dẫn', summary:'Từng bước rõ, dễ theo dõi và kiểm tra.',
        planning:'Xác định mục tiêu học tập, chia kiến thức theo bước, dùng ví dụ đơn giản, kết thúc bằng tóm tắt. Phân biệt thông tin đã có với nội dung cần kiểm chứng; không bịa số liệu.',
        visual:'Use stable instructional framing, simple examples, clean backgrounds and enough time to read each demonstrated action.', keywords:['giáo dục','hướng dẫn','bài học','giảng dạy','kiến thức']},
    {id:'documentary', title:'Tài liệu / lịch sử', summary:'Tái hiện có phân biệt với sự kiện và tư liệu thật.',
        planning:'Tổ chức theo câu hỏi, bối cảnh, bằng chứng được cung cấp và kết luận có giới hạn. Không bịa sự kiện hoặc nguồn; ghi rõ cảnh tái hiện, minh họa và điều chưa xác minh.',
        visual:'Use grounded observation, restrained camera work and illustrative reenactments only when clearly identified in the description. Do not invent authentic archival footage.', keywords:['phim tài liệu','lịch sử','tài liệu','khám phá khoa học']},
    {id:'travel', title:'Du lịch / khám phá', summary:'Toàn cảnh địa điểm, chi tiết đời sống, hành trình.',
        planning:'Xây dựng hành trình từ điểm mở đầu tới các điểm nổi bật và kết thúc. Giữ sự nhất quán địa lý; không tự xác nhận lịch mở cửa, giá hay thông tin địa điểm chưa có nguồn.',
        visual:'Combine establishing views, human-scale details and smooth motivated camera movement. Keep recognizable geography faithful to supplied references.', keywords:['du lịch','du ngoạn','khám phá địa điểm','hành trình']},
    {id:'food', title:'Ẩm thực / nấu ăn', summary:'Nguyên liệu, thao tác thật, món ăn hoàn chỉnh.',
        planning:'Sắp thứ tự nguyên liệu, chuẩn bị, chế biến và trình bày. Tôn trọng công thức do người dùng cung cấp; nếu thiếu thông tin thì không bịa thời gian, nhiệt độ hoặc mức độ an toàn.',
        visual:'Use overhead and close detail shots with clean food preparation, plausible ingredient continuity and realistic textures.', keywords:['ẩm thực','nấu ăn','công thức món','món ăn']},
    {id:'animation', title:'Hoạt hình / kể chuyện', summary:'Thiết kế nhân vật gốc, bối cảnh thống nhất.',
        planning:'Tạo nhân vật nguyên bản và quy tắc thế giới rõ ràng, diễn biến dễ theo dõi. Giữ phong cách, tỷ lệ và màu sắc nhân vật xuyên suốt; không sao chép nhân vật hoặc cảnh của phim có bản quyền.',
        visual:'Maintain original character design, proportions, palette, animation technique and readable actions across scenes.', keywords:['hoạt hình','animation','truyện cổ tích','truyện thiếu nhi']},
    {id:'celebration', title:'Chúc mừng / sự kiện', summary:'Không khí lễ hội, thông điệp tình cảm, kết thúc đẹp.',
        planning:'Mở đầu giới thiệu dịp lễ, phát triển không khí và khoảnh khắc đáng nhớ, kết thúc với lời chúc do người dùng yêu cầu hoặc hình ảnh chừa chỗ cho chữ chèn sau. Kiểm tra năm và tên theo đề bài.',
        visual:'Use festive details, warm human moments and cohesive lighting. Reserve clean space for later greeting text; do not generate text directly inside the clip.', keywords:['chúc mừng','năm mới','sinh nhật','giáng sinh','kỷ niệm','valentine','sự kiện']},
    {id:'news', title:'Tin tức / giải thích sự kiện', summary:'Thông tin rõ ràng, không dựng tin giả.',
        planning:'Chỉ tóm tắt sự kiện, ngày và dữ kiện được người dùng cung cấp hoặc nguồn đã xác minh. Nêu điều chưa rõ và không dựng lời phát biểu giả hoặc hình ảnh khiến cảnh minh họa bị hiểu là tư liệu thật.',
        visual:'Keep visuals illustrative and neutral. Never depict invented footage as authentic news evidence, and reserve room for source labels added in editing.', keywords:['tin tức','bản tin','thời sự','giải thích sự kiện']},
    {id:'property', title:'Bất động sản / không gian', summary:'Toàn cảnh, bố cục phòng, chi tiết vật liệu.',
        planning:'Giới thiệu lối vào, bố cục, từng khu vực và chi tiết. Bám sát ảnh hoặc bản vẽ được cung cấp; không bịa diện tích, giá, tiện ích hay biến hình kiến trúc.',
        visual:'Use level horizons and continuous spatial layout. Preserve measured room geometry and actual materials; avoid fabricated features.', keywords:['bất động sản','căn hộ','nhà đất','nội thất','kiến trúc']},
] as const;
export type VideoSkillId = typeof VIDEO_SKILLS[number]['id'];
export const getVideoSkill = (id: unknown) => VIDEO_SKILLS.find(skill=>skill.id===id) || VIDEO_SKILLS[0];
export const isVideoSkill = (id: unknown): id is VideoSkillId => VIDEO_SKILLS.some(skill=>skill.id===id);
const fold=(s:string)=>s.normalize('NFD').replace(/[\u0300-\u036f]/g,'').replace(/đ/gi,'d').toLowerCase().replace(/[^a-z0-9]+/g,' ').trim();
/** Conservative suggestion only: the user can always pick a different skill. */
export function suggestVideoSkill(idea:string): VideoSkillId {
    const text=' '+fold(idea.slice(0,50000))+' ';
    let winner: VideoSkillId='general', highest=0, tied=false;
    for(const skill of VIDEO_SKILLS) {
        let score=0;
        for(const keyword of skill.keywords) if(text.includes(' '+fold(keyword)+' ')) score+=fold(keyword).split(' ').length;
        if(score>highest){winner=skill.id;highest=score;tied=false;}
        else if(score>0 && score===highest)tied=true;
    }
    return tied?'general':winner;
}
