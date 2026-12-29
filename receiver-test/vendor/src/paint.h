#pragma once
namespace hw {
// Called only by the direct afterRendering connection. Repaint the last
// texture even between decoder callbacks since Qt clears its framebuffer.
static Rect where;                                       // of the picture, from the lower left corner
static Counter broken;
static U paint() {
    static U program, tex[2], width, height;
    bool playing=motion.active.get() && !source.paused() && !broken.get();
    if(!program && (!playing || !motion.ready.get())) return 0;
    static HANDLE lib=LoadLibraryW(L"libGLESv2.dll");
    if(!lib) return 120;
#define SP_WIDE(s) L##s
#define SP_GL(n,r,...) static auto n=(r(*)(__VA_ARGS__))GetProcAddressW(lib,L"gl" SP_WIDE(#n)); if(!n) return 121
    SP_GL(CreateProgram,U);
    SP_GL(DeleteProgram,void,U);
    SP_GL(CreateShader,U,U);
    SP_GL(ShaderSource,void,U,int,const char**,const int*);
    SP_GL(CompileShader,void,U);
    SP_GL(AttachShader,void,U,U);
    SP_GL(DeleteShader,void,U);
    SP_GL(BindAttribLocation,void,U,U,const char*);
    SP_GL(LinkProgram,void,U);
    SP_GL(GetProgramiv,void,U,U,int*);
    SP_GL(UseProgram,void,U);
    SP_GL(GetUniformLocation,int,U,const char*);
    SP_GL(Uniform1i,void,int,int);
    SP_GL(GenTextures,void,int,U*);
    SP_GL(DeleteTextures,void,int,U*);
    SP_GL(ActiveTexture,void,U);
    SP_GL(BindTexture,void,U,U);
    SP_GL(TexParameteri,void,U,U,int);
    SP_GL(TexImage2D,void,U,int,int,int,int,int,U,U,const void*);
    SP_GL(TexSubImage2D,void,U,int,int,int,int,int,U,U,const void*);
    SP_GL(GetIntegerv,void,U,int*);
    SP_GL(Viewport,void,int,int,int,int);
    SP_GL(IsEnabled,Byte,U);
    SP_GL(Enable,void,U);
    SP_GL(Disable,void,U);
    SP_GL(BindBuffer,void,U,U);
    SP_GL(GetVertexAttribiv,void,U,U,int*);
    SP_GL(GetVertexAttribPointerv,void,U,U,void**);
    SP_GL(VertexAttribPointer,void,U,int,U,Byte,int,const void*);
    SP_GL(EnableVertexAttribArray,void,U);
    SP_GL(DisableVertexAttribArray,void,U);
    SP_GL(DrawArrays,void,U,int,int);
    SP_GL(GetError,U);
    SP_GL(PixelStorei,void,U,int);
#undef SP_GL
#undef SP_WIDE
    if(!playing) {
        DeleteTextures(2,tex); DeleteProgram(program); program=0;
        return 0;
    }
    bool init=!program;
    const U vw=motion.vw,vh=motion.vh;
    const bool sized=init || width!=vw || height!=vh;
    if(init) {
        program=CreateProgram();
        if(!program) return 135;
        const char *src[]={
            "attribute vec2 p; varying mediump vec2 uv; void main(){gl_Position=vec4(p,0.,1.);uv=p*vec2(.5,-.5)+.5;}",
            // The phone sends full range, BT.601.
            "precision mediump float; varying mediump vec2 uv; uniform sampler2D luma,chroma;"
            "void main(){float y=texture2D(luma,uv).r;"
            "vec2 c=texture2D(chroma,uv).ra-.50196;"
            "gl_FragColor=vec4(y+1.402*c.y,y-.344*c.x-.714*c.y,y+1.772*c.x,1.);}"};
        for(U i=0;i<2;i++) {
            U shader=CreateShader(i?0x8B30:0x8B31);
            ShaderSource(shader,1,src+i,0); CompileShader(shader);
            AttachShader(program,shader); DeleteShader(shader);
        }
        BindAttribLocation(program,0,"p"); LinkProgram(program);
        int linked=0; GetProgramiv(program,0x8B82,&linked);
        if(!linked) { DeleteProgram(program); program=0; return 135; }
        GenTextures(2,tex);
    }
    const U texture=0xDE1, array=0x8892, unit=0x84C0;
    int viewport[4],prev,active,bound[2],buffer,align;
    GetIntegerv(0xBA2,viewport); GetIntegerv(0x8B8D,&prev);
    GetIntegerv(0x84E0,&active); GetIntegerv(0x8894,&buffer);
    GetIntegerv(0xCF5,&align); PixelStorei(0xCF5,1);
    U caps[]={0xBE2,0xB71,0xB90,0xC11,0xB44};
    Byte enabled[5];
    for(U i=0;i<5;i++) { enabled[i]=IsEnabled(caps[i]); Disable(caps[i]); }
    int attr[6]; void *ptr=0;
    U keys[]={0x8622,0x8623,0x8624,0x8625,0x886A,0x889F};
    for(U i=0;i<6;i++) GetVertexAttribiv(0,keys[i],attr+i);
    GetVertexAttribPointerv(0,0x8645,&ptr);
    UseProgram(program);
    bool upload=motion.ready.get();
    for(U i=0;i<2;i++) {
        ActiveTexture(unit+i); GetIntegerv(0x8069,bound+i); BindTexture(texture,tex[i]);
        U fmt=i?0x190A:0x1909;
        if(init) {
            Uniform1i(GetUniformLocation(program,i?"chroma":"luma"),i);
            for(U k=0;k<4;k++) TexParameteri(texture,0x2800+k,k<2?0x2601:0x812F);
        }
        if(sized) TexImage2D(texture,0,fmt,vw>>i,vh>>i,0,fmt,0x1401,0);
        if(upload) TexSubImage2D(texture,0,0,0,vw>>i,vh>>i,fmt,0x1401,motion.pixels+i*vw*vh);
    }
    width=vw; height=vh;
    static const float corners[]={-1,-1,1,-1,-1,1,1,1};
    BindBuffer(array,0); EnableVertexAttribArray(0);
    VertexAttribPointer(0,2,0x1406,0,0,corners);
    Viewport(where.x,where.y,where.w,where.h); DrawArrays(5,0,4);
    U error=GetError();
    BindBuffer(array,attr[5]); VertexAttribPointer(0,attr[1],attr[3],attr[4],attr[2],ptr);
    if(!attr[0]) DisableVertexAttribArray(0);
    BindBuffer(array,buffer);
    for(U i=0;i<5;i++) if(enabled[i]) Enable(caps[i]);
    for(U i=0;i<2;i++) { ActiveTexture(unit+i); BindTexture(texture,bound[i]); }
    ActiveTexture(active); UseProgram(prev); PixelStorei(0xCF5,align);
    Viewport(viewport[0],viewport[1],viewport[2],viewport[3]);
    if(error) return error;
    if(upload) {
        motion.drawn.put(motion.drawn.get()+1);
        motion.ready.put(0);
    }
    return 0;
}
}
