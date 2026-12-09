class A { int F(System.Threading.Tasks.Task<int> t) => t.Result; void G(System.Threading.Tasks.Task t) { t.Wait(); } }
