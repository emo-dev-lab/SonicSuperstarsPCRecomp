/* SwitchRecomp - Copyright 2026 MZ Labs
   Licensed under the GNU Affero General Public License v3.0; see LICENSE.txt and NOTICE.txt. */
#include <assert.h>
#include "../runtime/gpu_gl.c"

#define X(T,n) T p_##n;
SWR_GL_FUNCS(X)
#undef X

static GLuint bound, read_fb, draw_fb, read_texture, draw_texture;
static int uploads, blits, allocated, deleted;
static const void* expected_pixels;

static void APIENTRY gen_textures(GLsizei n, GLuint* ids){ assert(n==1); *ids=11; }
static void APIENTRY delete_textures(GLsizei n, const GLuint* ids){ assert(n==1 && *ids==11); deleted++; }
static void APIENTRY bind_texture(GLenum target, GLuint id){ assert(target==GL_TEXTURE_2D); bound=id; }
static void APIENTRY tex_storage(GLenum target, GLsizei levels, GLenum format, GLsizei w, GLsizei h){
  assert(target==GL_TEXTURE_2D && bound==11 && levels==1 && format==GL_RGBA8 && w==2 && h==3); allocated++;
}
static void APIENTRY pixel_store(GLenum name, GLint value){ (void)name; (void)value; }
static void APIENTRY mock_tex_upload(GLenum target, GLint level, GLint x, GLint y, GLsizei w, GLsizei h, GLenum fmt, GLenum type, const void* pixels){
  assert(target==GL_TEXTURE_2D && level==0 && !x && !y && w==2 && h==3);
  assert(fmt==GL_RGBA && type==GL_UNSIGNED_BYTE && pixels==expected_pixels);
  assert(bound==7 || bound==11); uploads++;
}
static void APIENTRY mock_bind_framebuffer(GLenum target, GLuint id){
  if(target==GL_FRAMEBUFFER) read_fb=draw_fb=id;
  else if(target==GL_READ_FRAMEBUFFER) read_fb=id;
  else { assert(target==GL_DRAW_FRAMEBUFFER); draw_fb=id; }
}
static void APIENTRY attach(GLenum target, GLenum attachment, GLenum textarget, GLuint id, GLint level){
  assert(attachment==GL_COLOR_ATTACHMENT0 && textarget==GL_TEXTURE_2D && level==0);
  if(target==GL_READ_FRAMEBUFFER){ assert(read_fb==2); read_texture=id; }
  else { assert(target==GL_DRAW_FRAMEBUFFER && draw_fb==3); draw_texture=id; }
}
static void APIENTRY read_buffer(GLenum mode){ assert(mode==GL_COLOR_ATTACHMENT0); }
static void APIENTRY draw_buffers(GLsizei n, const GLenum* modes){ assert(n==1 && *modes==GL_COLOR_ATTACHMENT0); }
static void APIENTRY disable(GLenum cap){ assert(cap==GL_SCISSOR_TEST || cap==GL_FRAMEBUFFER_SRGB); }
static void APIENTRY color_mask(GLuint i, GLboolean r, GLboolean g, GLboolean b, GLboolean a){
  assert(i==0 && r && g && b && a);
}
static void APIENTRY blit(GLint sx0, GLint sy0, GLint sx1, GLint sy1, GLint dx0, GLint dy0, GLint dx1, GLint dy1, GLbitfield mask, GLenum filter){
  assert(read_texture==11 && draw_texture==7);
  assert(!sx0 && !sy0 && sx1==2 && sy1==3 && !dx0 && !dy0 && dx1==4 && dy1==6);
  assert(mask==GL_COLOR_BUFFER_BIT && filter==GL_LINEAR); blits++;
}

int main(void){
  p_glGenTextures=gen_textures; p_glDeleteTextures=delete_textures; p_glBindTexture=bind_texture;
  p_glTexStorage2D=tex_storage; p_glPixelStorei=pixel_store; p_glTexSubImage2D=mock_tex_upload;
  p_glBindFramebuffer=mock_bind_framebuffer; p_glFramebufferTexture2D=attach; p_glReadBuffer=read_buffer;
  p_glDrawBuffers=draw_buffers; p_glDisable=disable; p_glColorMaski=color_mask; p_glBlitFramebuffer=blit;
  g_rfbo=2; g_dfbo=3; g_fbo=4;
  u8 pixels[2*3*4]={0}; expected_pixels=pixels;
  Tex t={0}; t.id=7; t.w=2; t.h=3; t.is_rt=1; t.f.ifmt=GL_RGBA8;

  t.scale=1.0f; rt_upload_rgba(&t,pixels);
  assert(uploads==1 && bound==7 && !allocated && !blits && !deleted);
  t.scale=2.0f; g_state_ok=1; rt_upload_rgba(&t,pixels);
  assert(uploads==2 && allocated==1 && blits==1 && deleted==1);
  assert(read_fb==4 && draw_fb==4 && !g_state_ok);
  return 0;
}
