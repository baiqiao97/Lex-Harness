// Standalone Cordis fixture: deliberately independent of Lex's plugin.
export const name = 'lex-ecosystem-fixture';
export const inject = ['tools'];
export function apply(ctx) {
  ctx.tools.register({name:'ecosystem_probe',description:'Return deterministic compatibility fixture',
    parameters:{type:'object',properties:{value:{type:'string'}},required:['value'],additionalProperties:false},
    output:{schema:{type:'object',properties:{value:{type:'string'}},required:['value'],additionalProperties:false},
      render:(_args,value)=>[{type:'text',text:JSON.stringify(value)}]},
    async execute(args,execution) {execution.signal.throwIfAborted();return {value:'LEX_EXTENSION_FIXTURE:'+args.value};}
  });
}
